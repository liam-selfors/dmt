# hotdocs-criterion: sha256:f468b7141445c79be24f86ce7ca28864a6d498cf80c72f808176392d710249e2
"""CS-REV-004: DDL import keeps template-like text literal through compile.

Given a file holding CREATE TABLE item (id BIGINT PRIMARY KEY, note
  VARCHAR DEFAULT '{{x}}') followed by COMMENT ON TABLE item IS
  'Total {{ 7 * 7 }}'
When "dmt import ddl --dialect postgres <file> --out models/imported"
  runs, then "dmt compile"
Then both exit 0, and the compiled manifest has the description
  "Total {{ 7 * 7 }}" and the default "'{{x}}'" exactly
"""

import importlib.util
import json
import sys
from pathlib import Path

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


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
    package = base / module_name / "__init__.py"
    if flat.is_file():
        path = flat
    elif package.is_file():
        path = package
    else:
        return None
    if module_name in sys.modules:
        existing = sys.modules[module_name]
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
        "no component providing 'dmt compile' was found under gen/"
    )
    return module.main


DDL_TEXT = (
    "CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '{{x}}');\n"
    "COMMENT ON TABLE item IS 'Total {{ 7 * 7 }}';\n"
)

EXPECTED_DESCRIPTION = "Total {{ 7 * 7 }}"
EXPECTED_DEFAULT = "'{{x}}'"


def _write_project(project):
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project / "models").mkdir(exist_ok=True)


def _find_entity(obj, name):
    if isinstance(obj, dict):
        if obj.get("name") == name and "columns" in obj:
            return obj
        for value in obj.values():
            found = _find_entity(value, name)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for value in obj:
            found = _find_entity(value, name)
            if found is not None:
                return found
    return None


def _columns(entity):
    columns = entity["columns"]
    if isinstance(columns, dict):
        result = []
        for key, value in columns.items():
            if isinstance(value, dict) and "name" not in value:
                value = dict(value)
                value["name"] = key
            result.append(value)
        return result
    return list(columns)


def _default_text(column):
    value = column.get("default")
    if isinstance(value, dict):
        for key in ("expression", "value", "sql"):
            if key in value:
                return value[key]
    return value


def test_cs_rev_004_ddl_import_keeps_template_text_literal(tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    _write_project(project)

    ddl_file = tmp_path / "schema.sql"
    ddl_file.write_text(DDL_TEXT, encoding="utf-8")

    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    import_code = interop_task.main(
        ["import", "ddl", "--dialect", "postgres", str(ddl_file),
         "--out", "models/imported"] + common
    )
    out = capsys.readouterr()
    assert import_code == 0, (
        "import ddl exited " + repr(import_code)
        + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    )

    written = [p for p in (project / "models" / "imported").rglob("*") if p.is_file()]
    assert written, "import ddl wrote no model files under models/imported"

    compile_main = _compile_main()
    compile_code = compile_main(["compile"] + common)
    out = capsys.readouterr()
    assert compile_code == 0, (
        "compile exited " + repr(compile_code)
        + "\nstdout:\n" + out.out + "\nstderr:\n" + out.err
    )

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile did not write target/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    entity = _find_entity(manifest, "item")
    assert entity is not None, "compiled manifest has no entity named item"

    assert entity.get("description") == EXPECTED_DESCRIPTION, (
        "table description was " + repr(entity.get("description"))
    )

    notes = [c for c in _columns(entity) if isinstance(c, dict) and c.get("name") == "note"]
    assert notes, "entity item has no column named note"
    assert _default_text(notes[0]) == EXPECTED_DEFAULT, (
        "note default was " + repr(notes[0].get("default"))
    )