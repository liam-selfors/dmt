# hotdocs-criterion: sha256:a97611a5e9056582ba7b6405b872ea7b7c957a9a050fb9dc68c2092cec664ccf
"""AC-COMP-008: default names for unique keys, indexes and checks."""
import importlib.util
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file:
        try:
            if Path(existing_file).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


MODEL_YAML = "\n".join(
    [
        "version: 1",
        "entities:",
        "  - name: orders",
        "    columns:",
        "      - name: a",
        "        type: integer",
        "      - name: b",
        "        type: integer",
        "      - name: c",
        "        type: integer",
        "      - name: code",
        "        type: string",
        "        unique: true",
        "    unique_keys:",
        "      - columns: [a, b]",
        "    indexes:",
        "      - columns: [c]",
        "    checks:",
        '      - expression: "a > 0"',
        "      - name: ck_named",
        '        expression: "b > 0"',
        '      - expression: "c > 0"',
        "",
    ]
)


def _names(items):
    return [field(item, "name") for item in items]


def test_ac_comp_008_default_constraint_names(tmp_path):
    project_config = _dependency("project-config")
    model_file_loader = _dependency("model-file-loader")

    project_dir = tmp_path / "shop"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models" / "orders.yml").write_text(MODEL_YAML, encoding="utf-8")

    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    if project.defaults.get("schema") is None:
        project.defaults["schema"] = target.schema
    if project.defaults.get("audit_schema") is None:
        project.defaults["audit_schema"] = target.schema

    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 1

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None, diagnostics

    nodes = field(manifest, "nodes")
    assert "entity.shop.orders" in nodes, diagnostics
    node = nodes["entity.shop.orders"]

    unique_keys = field(node, "unique_keys")
    assert _names(unique_keys) == ["uq_orders_a_b", "uq_orders_code"]
    assert [list(field(k, "columns")) for k in unique_keys] == [["a", "b"], ["code"]]

    indexes = field(node, "indexes")
    assert _names(indexes) == ["ix_orders_c"]
    assert [list(field(i, "columns")) for i in indexes] == [["c"]]

    checks = field(node, "checks")
    assert _names(checks) == ["ck_orders_1", "ck_named", "ck_orders_2"]
    assert [field(c, "expression") for c in checks] == ["a > 0", "b > 0", "c > 0"]