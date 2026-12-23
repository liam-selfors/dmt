# hotdocs-criterion: sha256:ba1dbc54fc64d0b1cdb0162987be596ede2c7322206089384774f776b2e3076a
"""CS-REV-004: DDL import keeps Jinja-looking text literal through compile.

Given a DDL file holding
    CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '{{x}}')
followed by
    COMMENT ON TABLE item IS 'Total {{ 7 * 7 }}'
when "dmt import ddl --dialect postgres <file> --out models/imported" runs,
then "dmt compile", both exit 0, and the compiled manifest has the
description "Total {{ 7 * 7 }}" and the default "'{{x}}'" exactly.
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


DESCRIPTION = "Total {{ 7 * 7 }}"
DEFAULT = "'{{x}}'"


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
    existing = sys.modules.get(module_name)
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return None
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _compile_main():
    for slug in ("compile-task", "dmt-cli"):
        module = _load_component(slug)
        if module is not None and hasattr(module, "main"):
            return module.main
    raise AssertionError("no component providing the compile verb was found")


def _write_project(project):
    (project / "models").mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )


def _walk(value):
    if isinstance(value, dict):
        yield value
        for v in value.values():
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)


def test_cs_rev_004_ddl_import_keeps_template_text_literal(tmp_path, capsys):
    project = tmp_path / "project"
    project.mkdir()
    _write_project(project)

    ddl_file = tmp_path / "item.sql"
    ddl_file.write_text(
        "CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '{{x}}');\n"
        + "COMMENT ON TABLE item IS 'Total {{ 7 * 7 }}';\n",
        encoding="utf-8",
    )

    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    import_code = interop_task.main(
        ["import", "ddl", "--dialect", "postgres", str(ddl_file),
         "--out", "models/imported"] + common
    )
    out = capsys.readouterr()
    assert import_code == 0, "import failed: " + out.out + out.err

    written = sorted(
        p for p in (project / "models" / "imported").rglob("*") if p.is_file()
    )
    assert written, "import wrote no model files"

    compile_main = _compile_main()
    compile_code = compile_main(["compile"] + common)
    out = capsys.readouterr()
    assert compile_code == 0, "compile failed: " + out.out + out.err

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    nodes = manifest.get("nodes", manifest) if isinstance(manifest, dict) else manifest
    entity = None
    for node in _walk(nodes):
        if node.get("name") == "item" and "columns" in node:
            entity = node
            break
    assert entity is not None, "manifest has no entity named item"

    assert field(entity, "description") == DESCRIPTION

    columns = field(entity, "columns")
    if isinstance(columns, dict):
        column_list = [
            dict(v, name=v.get("name", k)) if isinstance(v, dict) else v
            for k, v in columns.items()
        ]
    else:
        column_list = list(columns)
    note = next(c for c in column_list if field(c, "name") == "note")
    assert field(note, "default") == DEFAULT

    text = manifest_path.read_text(encoding="utf-8")
    assert "Total 49" not in text