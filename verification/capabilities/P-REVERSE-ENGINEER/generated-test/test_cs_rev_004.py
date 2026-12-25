# hotdocs-criterion: sha256:520a8c49af147d6dedaa0adc8ee44dd654357aa359f224c3df9ef50632416a74
import importlib.util
import json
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


def _load_component(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: "
        + json.dumps(db_path)
        + "\n"
        + "      schema: main\n"
    )
    (project_dir / "models").mkdir(exist_ok=True)


def _nodes(manifest):
    nodes = manifest.get("nodes", {}) if isinstance(manifest, dict) else {}
    if isinstance(nodes, dict):
        return list(nodes.values())
    return list(nodes)


def _columns(node):
    cols = node.get("columns", {})
    if isinstance(cols, dict):
        out = []
        for name, col in cols.items():
            if isinstance(col, dict):
                c = dict(col)
                c.setdefault("name", name)
                out.append(c)
        return out
    return [c for c in cols if isinstance(c, dict)]


def test_cs_rev_004_ddl_import_keeps_template_like_text(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)

    ddl_file = tmp_path / "schema.sql"
    ddl_file.write_text(
        "CREATE TABLE item (id BIGINT PRIMARY KEY, note VARCHAR DEFAULT '"
        + "{{x}}"
        + "');\n"
        + "COMMENT ON TABLE item IS '"
        + "Total {{ 7 * 7 }}"
        + "';\n"
    )

    common = ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]

    import_rc = interop_task.main(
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
    assert import_rc == 0

    written = list((project_dir / "models" / "imported").rglob("*.yml"))
    assert written, "import wrote no model files"

    compile_task = _load_component("compile-task")
    compile_rc = compile_task.main(["compile"] + common)
    assert compile_rc == 0

    manifest_path = project_dir / "target" / "manifest.json"
    assert manifest_path.is_file()
    manifest = json.loads(manifest_path.read_text())

    items = [
        n
        for n in _nodes(manifest)
        if isinstance(n, dict)
        and n.get("name") == "item"
        and (
            n.get("resource_type") in (None, "entity")
            or str(n.get("unique_id", "")).startswith("entity.")
        )
    ]
    assert len(items) == 1, "expected exactly one compiled entity item"
    item = items[0]

    assert item.get("description") == "Total {{ 7 * 7 }}"

    notes = [c for c in _columns(item) if c.get("name") == "note"]
    assert len(notes) == 1, "expected column note on item"
    assert notes[0].get("default") == "'{{x}}'"