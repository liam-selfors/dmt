# hotdocs-criterion: sha256:f953347d71a4242374a6f1691a87d7c5c752002a9c5b297a9ba0cbb8098d6e15
"""CS-REV-004: DDL import keeps template-like text literal through compile."""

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


def _load_compile_task():
    gen = next(
        p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "compile-task"
    path = (
        base / "compile_task.py"
        if (base / "compile_task.py").is_file()
        else base / "compile_task" / "__init__.py"
    )
    if "compile_task" in sys.modules:
        existing = sys.modules["compile_task"]
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "compile_task")


def _write_project(project):
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project / "dev.duckdb").resolve())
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


def _iter_dicts(value):
    if isinstance(value, dict):
        yield value
        for v in value.values():
            yield from _iter_dicts(v)
    elif isinstance(value, list):
        for v in value:
            yield from _iter_dicts(v)


def _find_entity(manifest, name):
    nodes = manifest.get("nodes") if isinstance(manifest, dict) else None
    if isinstance(nodes, dict):
        for uid, node in nodes.items():
            if isinstance(node, dict) and (
                uid == "entity.shop." + name
                or (
                    node.get("name") == name
                    and str(node.get("unique_id", uid)).startswith("entity.")
                )
            ):
                return node
    for d in _iter_dicts(manifest):
        if d.get("name") == name and "columns" in d:
            return d
    return None


def _find_column(entity, name):
    columns = entity.get("columns")
    if isinstance(columns, dict):
        if name in columns:
            return columns[name]
        for col in columns.values():
            if isinstance(col, dict) and col.get("name") == name:
                return col
    elif isinstance(columns, list):
        for col in columns:
            if isinstance(col, dict) and col.get("name") == name:
                return col
    return None


def test_cs_rev_004_ddl_import_keeps_template_text_literal(tmp_path, capsys):
    project = tmp_path / "project"
    _write_project(project)

    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    ddl_file = ddl_dir / "item.sql"
    ddl_text = (
        "CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '{{x}}');\n"
        "COMMENT ON TABLE item IS 'Total {{ 7 * 7 }}';\n"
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
    import_out = capsys.readouterr()
    assert import_code == 0, (
        "import exited " + repr(import_code) + "\n" + import_out.out + import_out.err
    )

    written = list((project / "models" / "imported").rglob("*.yml"))
    assert written, "dmt import ddl wrote no model files"

    compile_task = _load_compile_task()
    compile_code = compile_task.main(["compile"] + common)
    compile_out = capsys.readouterr()
    assert compile_code == 0, (
        "compile exited "
        + repr(compile_code)
        + "\n"
        + compile_out.out
        + compile_out.err
    )

    manifest_path = project / "target" / "manifest.json"
    assert manifest_path.is_file(), "compile wrote no target/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    entity = _find_entity(manifest, "item")
    assert entity is not None, "manifest has no entity item"
    assert field(entity, "description") == "Total {{ 7 * 7 }}"

    note = _find_column(entity, "note")
    assert note is not None, "entity item has no column note"
    assert field(note, "default") == "'{{x}}'"