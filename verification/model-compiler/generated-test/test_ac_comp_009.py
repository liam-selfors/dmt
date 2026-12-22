# hotdocs-criterion: sha256:9e8ad715b3d336c6678954c36df37183568c7405966fa497aa2b2158b00b11e9
"""AC-COMP-009: a column `references:` adds a single-column foreign key to the
referenced node's primary key; a multi-column primary key target gives E219."""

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


def _dep(slug):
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


def _positions(data):
    positions = {}
    counter = [1]

    def esc(seg):
        return str(seg).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _project(tmp_path):
    pc = _dep("project-config")
    project = pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "main",
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return project, target


def _doc(tmp_path, data):
    mfl = _dep("model-file-loader")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(tmp_path / "models" / "shop.yml"),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions=_positions(data))


CUSTOMER = {
    "name": "customer",
    "columns": [{"name": "id", "type": "bigint"}],
    "primary_key": ["id"],
}

ORDERS = {
    "name": "orders",
    "columns": [
        {"name": "id", "type": "bigint"},
        {"name": "customer_id", "type": "bigint", "references": "ref('customer')"},
    ],
    "primary_key": ["id"],
}

PAIR = {
    "name": "pair",
    "columns": [
        {"name": "a", "type": "integer"},
        {"name": "b", "type": "integer"},
    ],
    "primary_key": ["a", "b"],
}

LINE_ITEM = {
    "name": "line_item",
    "columns": [
        {"name": "id", "type": "bigint"},
        {"name": "x", "type": "integer", "references": "ref('pair')"},
    ],
    "primary_key": ["id"],
}


def test_column_references_adds_single_column_foreign_key(tmp_path):
    (tmp_path / "models").mkdir()
    project, target = _project(tmp_path)
    data = {"version": 1, "entities": [CUSTOMER, ORDERS]}
    result = model_compiler.compile_documents([_doc(tmp_path, data)], project, target)

    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert result.ok is True

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    fk = fks[0]
    assert field(fk, "name") == "fk_orders_customer"
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "entity.shop.customer"
    assert list(field(fk, "referenced_columns")) == ["id"]


def test_column_references_to_composite_primary_key_gives_e219(tmp_path):
    (tmp_path / "models").mkdir()
    project, target = _project(tmp_path)
    data = {"version": 1, "entities": [CUSTOMER, ORDERS, PAIR, LINE_ITEM]}
    result = model_compiler.compile_documents([_doc(tmp_path, data)], project, target)

    diags = field(result, "diagnostics")
    e219 = [d for d in diags if field(d, "code") == "E219"]
    assert e219, [str(d) for d in diags]
    for d in e219:
        assert field(d, "severity") == "error"
        node = field(d, "node")
        if node is not None:
            assert node == "entity.shop.line_item"
    assert any(
        field(d, "node") == "entity.shop.line_item" or "line_item" in str(d)
        for d in e219
    ), [str(d) for d in e219]

    # orders' reference is fine: no E219 attributed to orders
    assert not any(field(d, "node") == "entity.shop.orders" for d in e219)

    assert result.ok is False
    assert field(result, "manifest") is None