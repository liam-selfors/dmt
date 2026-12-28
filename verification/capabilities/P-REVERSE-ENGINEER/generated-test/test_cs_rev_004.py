# hotdocs-criterion: sha256:bdc8d60dde647bdd4b68a04f206df25f82000c80611d7f2f87d6ea4383709715
"""CS-REV-004: DDL import keeps template-like text verbatim through compile."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import catalog_introspector
import connectors
import ddl_importer
import diff_engine
import interop_task
import reverse_engineer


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


def _load_component(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if not path.is_file():
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _compile_main():
    for slug in ("compile-task", "dmt-cli"):
        module = _load_component(slug)
        if module is not None and hasattr(module, "main"):
            return module.main
    raise AssertionError("no component providing the compile verb was found")


def _write_project(project):
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")


def _iter_nodes(manifest):
    nodes = manifest.get("nodes", {}) if isinstance(manifest, dict) else {}
    if isinstance(nodes, dict):
        for uid, node in nodes.items():
            yield uid, node
    else:
        for node in nodes:
            yield node.get("unique_id"), node


def _find_item(manifest):
    found = []
    for uid, node in _iter_nodes(manifest):
        if not isinstance(node, dict):
            continue
        name = node.get("name")
        is_entity = (uid or "").startswith("entity.") or node.get(
            "resource_type"
        ) == "entity"
        if is_entity and isinstance(name, str) and name.lower() == "item":
            found.append(node)
    assert len(found) == 1, "expected exactly one entity item in the manifest"
    return found[0]


def _find_column(node, name):
    columns = node.get("columns")
    if isinstance(columns, dict):
        for key, col in columns.items():
            col_name = col.get("name", key) if isinstance(col, dict) else key
            if str(col_name).lower() == name:
                return col
    elif isinstance(columns, list):
        for col in columns:
            if str(col.get("name", "")).lower() == name:
                return col
    raise AssertionError("column " + repr(name) + " not found in entity item")


def test_cs_rev_004_ddl_import_keeps_braces_verbatim(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    _write_project(project)

    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    ddl_file = ddl_dir / "item.sql"
    ddl_text = (
        "CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '"
        + "{{x}}"
        + "');\n"
        + "COMMENT ON TABLE item IS 'Total "
        + "{{ 7 * 7 }}"
        + "';\n"
    )
    ddl_file.write_text(ddl_text, encoding="utf-8")

    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    import_code = interop_task.main(
        [
            "import",
            "ddl",
            "--dialect",
            "postgres",
            str(ddl_file),
            "--out",
            "models/imported",
        ]
        + common
    )
    assert import_code == 0

    imported = project / "models" / "imported"
    assert imported.is_dir()
    assert any(p.suffix in (".yml", ".yaml") for p in imported.rglob("*"))

    compile_main = _compile_main()
    compile_code = compile_main(["compile"] + common)
    assert compile_code == 0

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    item = _find_item(manifest)
    expected_description = "Total " + "{{ 7 * 7 }}"
    assert item.get("description") == expected_description

    note = _find_column(item, "note")
    default = note.get("default")
    expected_default = "'" + "{{x}}" + "'"
    if isinstance(default, dict):
        assert default.get("sql") == expected_default
    else:
        assert default == expected_default