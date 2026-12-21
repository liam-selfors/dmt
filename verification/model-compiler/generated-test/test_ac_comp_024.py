# hotdocs-criterion: sha256:d90a9bb26c47a979b565ea783819e9f8637666d19cad8279ba8b46063d377551
"""AC-COMP-024: unnamed unique key and index take the column's declared spelling.

Given an entity t with column Email string, an unnamed unique key on [EMAIL]
and an unnamed index on [email]
When compile_project runs
Then the unique key is named "uq_t_Email" and the index "ix_t_Email"
"""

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


def _load_dependency(slug):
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


MODEL_FILE = (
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


def test_ac_comp_024_unnamed_key_and_index_use_declared_column_spelling(tmp_path):
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models" / "t.yml").write_text(MODEL_FILE, encoding="utf-8")

    project_config = _load_dependency("project-config")
    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="shop",
        threads=4,
        credentials={"host": "localhost", "user": "dmt", "dbname": "shop"},
    )
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "public"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "public"

    result = model_compiler.compile_project(project, target)

    diagnostics = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    assert "entity.shop.t" in nodes, list(nodes)
    node = nodes["entity.shop.t"]

    unique_names = [field(k, "name") for k in field(node, "unique_keys")]
    assert unique_names == ["uq_t_Email"], unique_names

    index_names = [field(i, "name") for i in field(node, "indexes")]
    assert index_names == ["ix_t_Email"], index_names