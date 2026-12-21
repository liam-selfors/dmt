# hotdocs-criterion: sha256:16718b9c237f0156d2266c3d6e649db1e9bdd318ca99836dae886834705d4872
import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def build_manifest():
    mt = manifest_types

    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="customer_id", type="bigint", nullable=False),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
        original_file_path="models/customer.yml",
    )

    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="Orders",
        tags=["core"],
        meta={"owner_team": "sales"},
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(18,2)", nullable=True),
            mt.Column(
                name="status",
                type="varchar(10)",
                nullable=True,
                accepted_values=["a", "b"],
                meta={"x": 1},
            ),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["customer_id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
        checks=[
            mt.Check(name="ck_orders_1", expression="amount >= 0", enforcement="auto")
        ],
        indexes=[
            mt.Index(name="ix_orders_customer_id", columns=["customer_id"], unique=False)
        ],
        grants=[mt.Grant(privilege="select", to=["analyst"])],
        original_file_path="models/orders.yml",
    )

    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def test_ac_man_001_round_trip_rebuilds_dataclasses():
    m = build_manifest()

    d = manifest_types.manifest_to_dict(m)
    result = manifest_types.manifest_from_dict(d)

    assert result == m

    nodes = field(result, "nodes")
    assert len(nodes) == 2
    for node in nodes.values():
        assert isinstance(node, manifest_types.Node)

    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert isinstance(fks[0], manifest_types.ForeignKey)

    assert isinstance(field(orders, "primary_key"), manifest_types.KeyConstraint)
    assert all(isinstance(c, manifest_types.Check) for c in field(orders, "checks"))
    assert all(isinstance(i, manifest_types.Index) for i in field(orders, "indexes"))
    assert all(isinstance(g, manifest_types.Grant) for g in field(orders, "grants"))
    cols = field(orders, "columns")
    assert all(isinstance(c, manifest_types.Column) for c in cols)
    status = [c for c in cols if field(c, "name") == "status"][0]
    assert field(status, "accepted_values") == ["a", "b"]
    assert field(status, "meta") == {"x": 1}

    text = json.dumps(manifest_types.manifest_to_dict(m))
    assert isinstance(text, str)