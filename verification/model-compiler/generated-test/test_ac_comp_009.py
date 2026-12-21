# hotdocs-criterion: sha256:63a4e28d34b454555f1d14256062a92c97068a4793f4e45e354ddd20371d6ec3
"""AC-COMP-009: a column-level `references` adds a single-column foreign key
to the referenced node's primary key; a referenced node whose primary key is
not exactly one column gives E219."""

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


CUSTOMER = (
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "      - name: full_name\n"
    "        type: string\n"
    "    primary_key: [id]\n"
)

ORDERS = (
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: ref(\"customer\")\n"
    "    primary_key: [order_id]\n"
)

PAIR = (
    "  - name: pair\n"
    "    columns:\n"
    "      - name: a\n"
    "        type: bigint\n"
    "      - name: b\n"
    "        type: bigint\n"
    "    primary_key: [a, b]\n"
)

LINE_ITEM = (
    "  - name: line_item\n"
    "    columns:\n"
    "      - name: line_id\n"
    "        type: bigint\n"
    "      - name: x\n"
    "        type: bigint\n"
    "        references: ref(\"pair\")\n"
    "    primary_key: [line_id]\n"
)


def _compile(project_dir, entities_yaml):
    project_config = _dependency("project-config")
    model_file_loader = _dependency("model-file-loader")

    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\nentities:\n" + entities_yaml, encoding="utf-8"
    )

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
    return model_compiler.compile_documents(docs, project, target)


def _describe(result):
    return [str(d) for d in field(result, "diagnostics")]


def test_column_references_adds_single_column_foreign_key(tmp_path):
    result = _compile(tmp_path / "proj_ok", CUSTOMER + ORDERS)

    errors = [
        d for d in field(result, "diagnostics") if field(d, "severity") == "error"
    ]
    assert errors == [], _describe(result)
    assert result.ok is True
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    assert "entity.shop.customer" in nodes
    assert "entity.shop.orders" in nodes
    orders = nodes["entity.shop.orders"]

    fks = list(field(orders, "foreign_keys"))
    assert len(fks) == 1
    fk = fks[0]
    assert field(fk, "name") == "fk_orders_customer"
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "entity.shop.customer"
    assert list(field(fk, "referenced_columns")) == ["id"]


def test_column_references_to_composite_primary_key_is_e219(tmp_path):
    result = _compile(
        tmp_path / "proj_bad", CUSTOMER + ORDERS + PAIR + LINE_ITEM
    )

    diagnostics = list(field(result, "diagnostics"))
    e219 = [d for d in diagnostics if field(d, "code") == "E219"]
    assert e219, _describe(result)
    for d in e219:
        assert field(d, "severity") == "error"
        # Only line_item's reference is at fault, never orders' valid one.
        assert field(d, "node") in (None, "entity.shop.line_item"), str(d)

    assert result.ok is False
    assert field(result, "manifest") is None