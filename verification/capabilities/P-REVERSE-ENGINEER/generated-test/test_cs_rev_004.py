# hotdocs-criterion: sha256:34d212df176331e2a8395e8921a6ecfccb7ba9c3a37524ef015de2f7f3c82d6e
"""CS-REV-004: DDL import keeps template-like text verbatim through compile.

Given a DDL file holding
    CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '{{x}}')
followed by
    COMMENT ON TABLE item IS 'Total {{ 7 * 7 }}'
when "dmt import ddl --dialect postgres <file> --out models/imported" runs,
then "dmt compile",
both exit 0, and the compiled manifest has the description
"Total {{ 7 * 7 }}" and the default "'{{x}}'" exactly.
"""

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
    assert path.is_file(), "cannot find component " + slug + " at " + str(base)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def _walk_dicts(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk_dicts(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_dicts(v)


def _columns_of(node):
    cols = node.get("columns")
    if isinstance(cols, dict):
        out = []
        for key, col in cols.items():
            if isinstance(col, dict):
                c = dict(col)
                c.setdefault("name", key)
                out.append(c)
        return out
    if isinstance(cols, list):
        return [c for c in cols if isinstance(c, dict)]
    return []


def _find_item_entity(manifest):
    candidates = [
        d
        for d in _walk_dicts(manifest)
        if isinstance(d.get("name"), str)
        and d.get("name").lower() == "item"
        and "columns" in d
    ]
    assert candidates, "no node named item in the compiled manifest"
    preferred = [
        d
        for d in candidates
        if isinstance(d.get("unique_id"), str) and d["unique_id"].startswith("entity.")
    ]
    return (preferred or candidates)[0]


def test_cs_rev_004_ddl_import_keeps_template_text_verbatim(tmp_path, capsys):
    project_dir = tmp_path / "project"
    _write_project(project_dir)

    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    ddl_file = ddl_dir / "schema.sql"
    ddl_text = (
        "CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '{{x}}');\n"
        "COMMENT ON TABLE item IS 'Total {{ 7 * 7 }}';\n"
    )
    ddl_file.write_text(ddl_text, encoding="utf-8")

    common = ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]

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
    out = capsys.readouterr()
    assert import_code == 0, (
        "import ddl exited " + repr(import_code) + "\n" + out.out + "\n" + out.err
    )

    imported = project_dir / "models" / "imported"
    written = [p for p in imported.rglob("*.yml")] if imported.is_dir() else []
    assert written, "dmt import ddl wrote no model files under models/imported"

    compile_task = _load_component("compile-task")
    compile_code = compile_task.main(["compile"] + common)
    out = capsys.readouterr()
    assert compile_code == 0, (
        "compile exited " + repr(compile_code) + "\n" + out.out + "\n" + out.err
    )

    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    node = _find_item_entity(manifest)
    assert node.get("description") == "Total {{ 7 * 7 }}", (
        "table description was " + repr(node.get("description"))
    )

    note_cols = [
        c
        for c in _columns_of(node)
        if isinstance(c.get("name"), str) and c["name"].lower() == "note"
    ]
    assert note_cols, "item has no column note in the compiled manifest"
    assert note_cols[0].get("default") == "'{{x}}'", (
        "note default was " + repr(note_cols[0].get("default"))
    )