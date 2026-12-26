# hotdocs-criterion: sha256:ef92596b97a31e10ca1f360daa0df212440b95c3323cab2b6939ce8f881bd1e8
"""CS-REV-004: DDL import keeps Jinja-like text verbatim through compile.

Given a file holding CREATE TABLE item (id BIGINT PRIMARY KEY, note
VARCHAR DEFAULT '{{x}}') followed by COMMENT ON TABLE item IS
'Total {{ 7 * 7 }}', when "dmt import ddl --dialect postgres <file>
--out models/imported" runs, then "dmt compile", both exit 0, and the
compiled manifest has the description "Total {{ 7 * 7 }}" and the
default "'{{x}}'" exactly.
"""

import importlib.util
import json
import os
import sys
from pathlib import Path

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


EXPECTED_DESCRIPTION = "Total {{ 7 * 7 }}"
EXPECTED_DEFAULT = "'{{x}}'"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen"
    )


def _component_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg, module_name
    return None, module_name


def _load_component(slug):
    path, module_name = _component_path(slug)
    if path is None:
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _compile_main():
    module = _load_component("compile-task")
    if module is not None and hasattr(module, "main"):
        return module.main
    module = _load_component("dmt-cli")
    assert module is not None and hasattr(module, "main"), (
        "neither compile-task nor dmt-cli could be found under gen/"
    )
    return module.main


def _write_project(project):
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: "
        + json.dumps(str(project / "dev.duckdb"))
        + "\n"
        + "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project / "models").mkdir(exist_ok=True)


def _iter_nodes(manifest):
    nodes = manifest.get("nodes", {}) if isinstance(manifest, dict) else {}
    if isinstance(nodes, dict):
        for uid, node in nodes.items():
            yield uid, node
    elif isinstance(nodes, list):
        for node in nodes:
            uid = node.get("unique_id") if isinstance(node, dict) else None
            yield uid, node


def _find_item_entity(manifest):
    for uid, node in _iter_nodes(manifest):
        if not isinstance(node, dict):
            continue
        name = node.get("name")
        is_entity = node.get("resource_type") in (None, "entity") or (
            isinstance(uid, str) and uid.startswith("entity.")
        )
        if is_entity and isinstance(name, str) and name.lower() == "item":
            return node
    return None


def _find_column(entity, column_name):
    columns = entity.get("columns")
    if isinstance(columns, dict):
        for key, col in columns.items():
            name = col.get("name", key) if isinstance(col, dict) else key
            if isinstance(name, str) and name.lower() == column_name:
                return col
    elif isinstance(columns, list):
        for col in columns:
            if isinstance(col, dict):
                name = col.get("name")
                if isinstance(name, str) and name.lower() == column_name:
                    return col
    return None


def test_cs_rev_004_ddl_import_keeps_braces_verbatim(tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    _write_project(project)

    ddl = (
        "CREATE TABLE item (\n"
        + "    id BIGINT PRIMARY KEY,\n"
        + "    note VARCHAR DEFAULT '{{x}}'\n"
        + ");\n"
        + "\n"
        + "COMMENT ON TABLE item IS 'Total {{ 7 * 7 }}';\n"
    )
    ddl_file = tmp_path / "item.sql"
    ddl_file.write_text(ddl, encoding="utf-8")

    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    import_rc = interop_task.main(
        ["import", "ddl", "--dialect", "postgres", str(ddl_file),
         "--out", "models/imported"] + common
    )
    import_out = capsys.readouterr()
    assert import_rc == 0, (
        "import exited " + repr(import_rc)
        + "\nstdout:\n" + import_out.out + "\nstderr:\n" + import_out.err
    )

    written = [p for p in (project / "models" / "imported").rglob("*.yml")]
    assert written, "dmt import ddl wrote no model files under models/imported"

    compile_main = _compile_main()
    compile_rc = compile_main(["compile"] + common)
    compile_out = capsys.readouterr()
    assert compile_rc == 0, (
        "compile exited " + repr(compile_rc)
        + "\nstdout:\n" + compile_out.out + "\nstderr:\n" + compile_out.err
    )

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "dmt compile wrote no target/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    entity = _find_item_entity(manifest)
    assert entity is not None, "the compiled manifest has no entity item"

    assert entity.get("description") == EXPECTED_DESCRIPTION, (
        "description is " + repr(entity.get("description"))
        + ", expected " + repr(EXPECTED_DESCRIPTION)
    )

    note = _find_column(entity, "note")
    assert note is not None, "entity item has no column note"
    assert isinstance(note, dict)
    assert note.get("default") == EXPECTED_DEFAULT, (
        "default is " + repr(note.get("default"))
        + ", expected " + repr(EXPECTED_DEFAULT)
    )