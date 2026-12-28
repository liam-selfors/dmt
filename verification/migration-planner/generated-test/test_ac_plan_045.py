# hotdocs-criterion: sha256:2072743521e12be23c7c8f9324afeefb6c7135f7dbd8a59c17a552b2642f6c69
import importlib.util
import sys
from pathlib import Path

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def load_dependency(slug):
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _strings(value, out):
    if isinstance(value, str):
        out.append(value)
    elif isinstance(value, dict):
        for v in value.values():
            _strings(v, out)
    elif isinstance(value, (list, tuple, set, frozenset)):
        for v in value:
            _strings(v, out)
    elif hasattr(value, "__dict__"):
        for v in vars(value).values():
            _strings(v, out)
    return out


def _build(mt):
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="item_id", type="integer"),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"], enforcement="native"),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_item",
                columns=["item_id"],
                ref_unique_id="entity.shop.item",
                referenced_columns=["id"],
                enforcement="native",
            )
        ],
        original_file_path="models/orders.yml",
    )
    item = mt.Node(
        unique_id="entity.shop.item",
        resource_type="entity",
        package="shop",
        name="item",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="order_id", type="integer"),
        ],
        primary_key=mt.KeyConstraint(name="pk_item", columns=["id"], enforcement="native"),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_order",
                columns=["order_id"],
                ref_unique_id="entity.shop.orders",
                referenced_columns=["id"],
                enforcement="native",
            )
        ],
        original_file_path="models/item.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": orders, "entity.shop.item": item},
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )
    return manifest, catalog


def test_ac_plan_045_foreign_key_cycle_added_after_tables_additive():
    mt = load_dependency("manifest-types")
    dc = load_dependency("dialect-core")
    dg = load_dependency("dependency-graph")

    manifest, catalog = _build(mt)

    cyclic = dg.cyclic_foreign_keys(manifest)
    cyclic_strings = _strings(cyclic, [])
    assert "fk_item" in cyclic_strings
    assert "fk_order" in cyclic_strings

    dialect = dc.BaseDialect()
    p = migration_planner.plan(manifest, catalog, dialect)

    steps = list(field(p, "steps"))
    assert steps

    create_steps = [s for s in steps if field(s, "kind") == "create_table"]
    created = {field(s, "relation_key") for s in create_steps}
    assert {"core.orders", "core.item"} <= created
    for s in create_steps:
        assert "FOREIGN KEY" not in field(s, "sql").upper()
    last_create = max(field(s, "index") for s in create_steps)

    for fk, rel, uid in (
        ("fk_item", "core.orders", "entity.shop.orders"),
        ("fk_order", "core.item", "entity.shop.item"),
    ):
        matches = [
            s
            for s in steps
            if field(s, "kind") == "add_constraint" and fk in field(s, "sql")
        ]
        assert len(matches) == 1, (fk, [field(s, "sql") for s in steps])
        s = matches[0]
        assert field(s, "phase") == "add_constraint"
        assert field(s, "classification") == "additive"
        assert field(s, "can_be_refused") is False
        assert field(s, "unique_id") == uid
        assert field(s, "relation_key") == rel
        assert field(s, "description") == "add foreign_key " + fk + " on " + rel
        assert field(s, "index") > last_create

    for s in steps:
        assert field(s, "classification") == "additive", field(s, "description")

    assert field(p, "has_destructive") is False
    summary = field(p, "summary")
    assert field(summary, "safe") == 0
    assert field(summary, "destructive") == 0