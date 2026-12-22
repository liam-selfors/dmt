# hotdocs-criterion: sha256:4cd3d254043db08b335ba6976f3b530b010e88f4e4e428fe6ba86fda44b82460
import importlib.util
import sys
from pathlib import Path

import model_compiler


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
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: t\n"
    "    columns:\n"
    "      - name: Email\n"
    "        type: string\n"
    "    unique_keys:\n"
    "      - columns: [EMAIL]\n"
    "    indexes:\n"
    "      - columns: [email]\n"
)


def test_ac_comp_024_unnamed_keys_use_declared_column_spelling(tmp_path):
    project_config = _load_dep("project-config")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models" / "t.yml").write_text(MODEL_YAML, encoding="utf-8")

    project = project_config.load_project(str(project_dir))
    defaults = field(project, "defaults")
    if isinstance(defaults, dict):
        if defaults.get("schema") is None:
            defaults["schema"] = "public"
        if defaults.get("audit_schema") is None:
            defaults["audit_schema"] = "public"

    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="db",
        threads=4,
        credentials={"host": "localhost", "user": "u", "dbname": "db"},
    )

    result = model_compiler.compile_project(project, target)

    diagnostics = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    assert "entity.shop.t" in nodes, list(nodes)
    node = nodes["entity.shop.t"]

    unique_keys = field(node, "unique_keys")
    uk_names = [field(uk, "name") for uk in unique_keys]
    assert uk_names == ["uq_t_Email"], uk_names

    indexes = field(node, "indexes")
    ix_names = [field(ix, "name") for ix in indexes]
    assert ix_names == ["ix_t_Email"], ix_names