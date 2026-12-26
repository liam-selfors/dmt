# hotdocs-criterion: sha256:079d9753fb0fa339967ab8f5976d403a196508e8c6a150154042ccb5063b9bed
"""CS-REV-004: DDL import keeps template-like text verbatim through compile.

Given a file holding
    CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '{{x}}')
followed by
    COMMENT ON TABLE item IS 'Total {{ 7 * 7 }}'
When "dmt import ddl --dialect postgres <file> --out models/imported" runs,
then "dmt compile"
Then both exit 0, and the compiled manifest has the description
"Total {{ 7 * 7 }}" and the default "'{{x}}'" exactly.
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


DDL_TEXT = (
    "CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '{{x}}');\n"
    "COMMENT ON TABLE item IS 'Total {{ 7 * 7 }}';\n"
)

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


def get_field(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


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
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _compile_main():
    compile_task = _load_component("compile-task")
    if compile_task is not None and hasattr(compile_task, "main"):
        return compile_task.main
    dmt_cli = _load_component("dmt-cli")
    assert dmt_cli is not None, "neither compile-task nor dmt-cli could be found"
    return dmt_cli.main


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "models").mkdir(exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: "
        + repr(db_path)
        + "\n"
        + "      schema: main\n"
    )


def _nodes(manifest):
    nodes = get_field(manifest, "nodes")
    if nodes is None:
        return []
    if isinstance(nodes, dict):
        return list(nodes.values())
    return list(nodes)


def _find_item_entity(manifest):
    for node in _nodes(manifest):
        uid = str(get_field(node, "unique_id", "") or "")
        name = get_field(node, "name")
        resource = get_field(node, "resource_type")
        is_entity = uid.startswith("entity.") or resource == "entity"
        if is_entity and (name == "item" or uid.endswith(".item")):
            return node
    return None


def _columns(node):
    cols = get_field(node, "columns")
    if cols is None:
        return []
    if isinstance(cols, dict):
        out = []
        for key, col in cols.items():
            if isinstance(col, dict) and "name" not in col:
                col = dict(col)
                col["name"] = key
            out.append(col)
        return out
    return list(cols)


def test_cs_rev_004_import_ddl_keeps_template_text_verbatim(tmp_path):
    project_dir = tmp_path / "project"
    _write_project(project_dir)

    ddl_dir = tmp_path / "ddl"
    ddl_dir.mkdir()
    ddl_file = ddl_dir / "item.sql"
    ddl_file.write_text(DDL_TEXT)

    common = [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]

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
    assert import_code == 0, "dmt import ddl exited " + repr(import_code)

    imported_dir = project_dir / "models" / "imported"
    written = [p for p in imported_dir.rglob("*.yml")] if imported_dir.exists() else []
    assert written, "dmt import ddl wrote no model files under models/imported"

    compile_main = _compile_main()
    compile_code = compile_main(["compile"] + common)
    assert compile_code == 0, "dmt compile exited " + repr(compile_code)

    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file(), "dmt compile wrote no target/manifest.json"
    manifest = json.loads(manifest_path.read_text())

    item = _find_item_entity(manifest)
    assert item is not None, "the compiled manifest has no entity item"

    assert get_field(item, "description") == EXPECTED_DESCRIPTION, (
        "entity description is " + repr(get_field(item, "description"))
    )

    note = None
    for col in _columns(item):
        if get_field(col, "name") == "note":
            note = col
            break
    assert note is not None, "entity item has no column note"
    assert get_field(note, "default") == EXPECTED_DEFAULT, (
        "column note default is " + repr(get_field(note, "default"))
    )