# hotdocs-criterion: sha256:01d1c57dc9fdccd6a568ad8f9eef9f9b8153e805a82979c56bb796401e44c170
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    dirs = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            dirs.append(p)
            break
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen.resolve())
    test_here = Path(__file__).resolve()
    for p in test_here.parents:
        cand = p / "gen"
        if cand.is_dir():
            dirs.append(cand.resolve())
            break
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


_CACHE = {}


def dependency(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    candidates = []
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            candidates.append(flat)
        elif pkg.is_file():
            candidates.append(pkg)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file:
            real = os.path.realpath(existing_file)
            if not candidates or any(os.path.realpath(str(c)) == real for c in candidates):
                _CACHE[slug] = existing
                return existing
    assert candidates, "cannot locate dependency " + repr(slug) + " under " + repr(
        [str(d) for d in _gen_dirs()]
    )
    module = load_module(str(candidates[0]), module_name)
    _CACHE[slug] = module
    return module


def mt():
    return dependency("manifest-types")


def dc():
    return dependency("dialect-core")


def col(name, type_text="bigint", nullable=True, catalog=False):
    meta = {"physical_type": type_text.upper()} if catalog else {}
    return mt().Column(name=name, type=type_text, nullable=nullable, meta=meta)


def desired_manifest():
    m = mt()
    customer = m.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[col("id", nullable=False)],
        primary_key=m.KeyConstraint(name="pk_customer", columns=["id"], enforcement="native"),
        original_file_path="models/customer.yml",
    )
    orders = m.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            col("id", nullable=False),
            col("ref", "string"),
            col("customer_id"),
        ],
        primary_key=m.KeyConstraint(name="pk_orders", columns=["id"], enforcement="native"),
        unique_keys=[
            m.KeyConstraint(name="uq_orders_ref", columns=["ref"], enforcement="informational")
        ],
        foreign_keys=[
            m.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
                enforcement="native",
            )
        ],
        original_file_path="models/orders.yml",
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def catalog_manifest(fk_ref_table):
    m = mt()
    customer = m.Node(
        unique_id="table.core.customer",
        resource_type="table",
        name="customer",
        schema="core",
        columns=[col("id", nullable=False, catalog=True)],
        primary_key=m.KeyConstraint(name="customer_pkey", columns=["id"]),
        original_file_path=None,
    )
    client = m.Node(
        unique_id="table.core.client",
        resource_type="table",
        name="client",
        schema="core",
        columns=[col("id", nullable=False, catalog=True)],
        primary_key=m.KeyConstraint(name="client_pkey", columns=["id"]),
        original_file_path=None,
    )
    orders = m.Node(
        unique_id="table.core.orders",
        resource_type="table",
        name="orders",
        schema="core",
        columns=[
            col("id", nullable=False, catalog=True),
            m.Column(name="ref", type="string", nullable=True, meta={"physical_type": "VARCHAR"}),
            col("customer_id", catalog=True),
        ],
        primary_key=m.KeyConstraint(name="orders_id_pkey", columns=["ID"]),
        unique_keys=[m.KeyConstraint(name="orders_ref_key", columns=["ref"])],
        foreign_keys=[
            m.ForeignKey(
                name="x_fk",
                columns=["customer_id"],
                ref_unique_id="table.core." + fk_ref_table,
                referenced_columns=["id"],
            )
        ],
        original_file_path=None,
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            customer.unique_id: customer,
            client.unique_id: client,
            orders.unique_id: orders,
        },
    )


MODES = {
    "entity.shop.orders": {
        "pk_orders": "native",
        "uq_orders_ref": "informational",
        "fk_orders_customer": "native",
    },
    "entity.shop.customer": {"pk_customer": "native"},
}


def constraint_changes(change_set):
    return [
        c
        for c in field(change_set, "changes")
        if field(c, "kind") in ("add_constraint", "drop_constraint")
        and field(c, "relation_key") == "core.orders"
    ]


def test_structurally_matched_constraints_produce_no_changes():
    result = diff_engine.diff(
        desired_manifest(), catalog_manifest("customer"), dc().BaseDialect(), MODES
    )
    changes = constraint_changes(result)
    assert changes == [], [
        (field(c, "kind"), field(c, "constraint"), field(c, "detail")) for c in changes
    ]


def test_foreign_key_with_different_referenced_relation_is_added_and_dropped():
    result = diff_engine.diff(
        desired_manifest(), catalog_manifest("client"), dc().BaseDialect(), MODES
    )
    changes = constraint_changes(result)
    summary = [(field(c, "kind"), field(c, "constraint"), field(c, "detail")) for c in changes]

    adds = [
        c
        for c in changes
        if field(c, "kind") == "add_constraint" and field(c, "constraint") == "fk_orders_customer"
    ]
    assert len(adds) == 1, summary
    add_detail = field(adds[0], "detail")
    assert field(add_detail, "mode") == "native"

    drops = [
        c
        for c in changes
        if field(c, "kind") == "drop_constraint"
        and field(field(c, "detail"), "name") == "x_fk"
    ]
    assert len(drops) == 1, summary

    assert len(changes) == 2, summary