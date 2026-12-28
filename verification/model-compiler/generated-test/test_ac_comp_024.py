# hotdocs-criterion: sha256:b12d6ae22f54f7c1dae5f879206e5e20f29e96f4aef2805619bf5eeca4a079fe
"""AC-COMP-024: unnamed unique keys and indexes get default names that use
each column's declared spelling (R-COMP-008, R-COMP-014)."""

import importlib.util
import os
import sys
from pathlib import Path

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    here = Path(model_compiler.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p.parent
    return None


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    root = _tool_root()
    assert root is not None, "could not locate the tool's gen directory"
    base = root / "gen" / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    path = flat if flat.is_file() else pkg
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ac_comp_024_default_names_use_declared_column_spelling(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    _write(
        project_dir / "dmt_project.yml",
        "name: shop\n" + "config-version: 1\n",
    )
    model_text = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: t\n"
        + "    columns:\n"
        + "      - name: Email\n"
        + "        type: string\n"
        + "    unique_keys:\n"
        + "      - columns: [EMAIL]\n"
        + "    indexes:\n"
        + "      - columns: [email]\n"
    )
    _write(project_dir / "models" / "t.yml", model_text)

    project_config = _load_dependency("project-config")
    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": os.path.join(str(tmp_path), "dev.duckdb")},
    )

    result = model_compiler.compile_project(project, target)

    diagnostics = field(result, "diagnostics")
    assert field(result, "ok"), "compile failed: " + repr([str(d) for d in diagnostics])
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    node = None
    for uid, n in nodes.items():
        if field(n, "resource_type") == "entity" and str(field(n, "name")).lower() == "t":
            node = n
            break
    assert node is not None, "entity t not found in manifest nodes: " + repr(list(nodes))

    uq_names = [field(k, "name") for k in field(node, "unique_keys")]
    ix_names = [field(i, "name") for i in field(node, "indexes")]

    assert uq_names == ["uq_t_Email"]
    assert ix_names == ["ix_t_Email"]