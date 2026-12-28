# hotdocs-criterion: sha256:daeae6a8979777626d165c627918f27b70ec5f1309523066b75bcb60866e5433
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


CUSTOMER_ORDERS_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    primary_key: [id]\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "  - name: orders\n"
    "    primary_key: [order_id]\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: ref(\"customer\")\n"
)

PAIR_LINE_ITEM_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: pair\n"
    "    primary_key: [a, b]\n"
    "    columns:\n"
    "      - name: a\n"
    "        type: integer\n"
    "      - name: b\n"
    "        type: integer\n"
    "  - name: line_item\n"
    "    primary_key: [line_id]\n"
    "    columns:\n"
    "      - name: line_id\n"
    "        type: bigint\n"
    "      - name: x\n"
    "        type: integer\n"
    "        references: ref(\"pair\")\n"
)


def _compile(tmp_path, files):
    project_dir = tmp_path / "proj"
    _write(project_dir / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    for name, text in files.items():
        _write(project_dir / "models" / name, text)

    project_config = _load_dep("project-config")
    loader = _load_dep("model-file-loader")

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
    docs = loader.load_all(project, target=target)
    return model_compiler.compile_documents(docs, project, target)


def test_column_references_adds_single_column_fk(tmp_path):
    result = _compile(tmp_path, {"shop.yml": CUSTOMER_ORDERS_YML})
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    matching = [fk for fk in fks if field(fk, "name") == "fk_orders_customer"]
    assert len(matching) == 1, [field(fk, "name") for fk in fks]
    fk = matching[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "entity.shop.customer"
    assert list(field(fk, "referenced_columns")) == ["id"]


def test_column_references_composite_pk_gives_e219(tmp_path):
    result = _compile(tmp_path, {"line.yml": PAIR_LINE_ITEM_YML})
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    diags = field(result, "diagnostics")
    e219 = [d for d in diags if field(d, "code") == "E219"]
    assert e219, [str(d) for d in diags]
    assert any(field(d, "severity") == "error" for d in e219)
    for d in e219:
        assert field(d, "node") in (None, "entity.shop.line_item")