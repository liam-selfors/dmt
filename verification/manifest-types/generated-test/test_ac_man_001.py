# hotdocs-criterion: sha256:a163e6b5477ef26584570da9a60a0388a8724b1ac21ab207f16deb1d9b12a22f
import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_manifest():
    Manifest = manifest_types.Manifest
    Node = manifest_types.Node
    Column = manifest_types.Column
    KeyConstraint = manifest_types.KeyConstraint
    ForeignKey = manifest_types.ForeignKey
    Check = manifest_types.Check
    Index = manifest_types.Index
    Grant = manifest_types.Grant

    customer = Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="Customers",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            Column(
                name="customer_id",
                type="bigint",
                nullable=False,
                default=None,
                identity=False,
                description="",
                classification=None,
                tags=[],
                accepted_values=None,
                meta={},
                renamed_from=None,
            )
        ],
        primary_key=KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/customer.yml",
    )

    orders = Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=["finance"],
        owner=None,
        meta={},
        columns=[
            Column(
                name="order_id",
                type="bigint",
                nullable=False,
                default=None,
                identity=False,
                description="",
                classification=None,
                tags=[],
                accepted_values=None,
                meta={},
                renamed_from=None,
            ),
            Column(
                name="customer_id",
                type="bigint",
                nullable=False,
                default=None,
                identity=False,
                description="",
                classification=None,
                tags=[],
                accepted_values=None,
                meta={},
                renamed_from=None,
            ),
            Column(
                name="status",
                type="varchar(10)",
                nullable=True,
                default=None,
                identity=False,
                description="Order status",
                classification=None,
                tags=[],
                accepted_values=["a", "b"],
                meta={"x": 1},
                renamed_from=None,
            ),
        ],
        primary_key=KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
        unique_keys=[],
        foreign_keys=[
            ForeignKey(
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
            Check(name="ck_orders_1", expression="order_id >= 0", enforcement="auto")
        ],
        indexes=[
            Index(name="ix_orders_customer_id", columns=["customer_id"], unique=False)
        ],
        physical={},
        grants=[Grant(privilege="select", to=["analyst"])],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )

    return Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000001",
        },
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )


def _assert_plain_json(value, path="$"):
    if isinstance(value, dict):
        for k, v in value.items():
            assert isinstance(k, str), "non-str key at " + path
            _assert_plain_json(v, path + "." + k)
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _assert_plain_json(v, path + "[" + str(i) + "]")
    else:
        assert value is None or type(value) in (str, int, float, bool), (
            "non-JSON value of type " + type(value).__name__ + " at " + path
        )


def test_ac_man_001_round_trip():
    m = _build_manifest()

    d = manifest_types.manifest_to_dict(m)
    assert isinstance(d, dict)
    _assert_plain_json(d)
    # json.dumps of manifest_to_dict(m) succeeds
    json.dumps(manifest_types.manifest_to_dict(m))

    result = manifest_types.manifest_from_dict(manifest_types.manifest_to_dict(m))

    assert isinstance(result, manifest_types.Manifest)
    assert result == m

    nodes = field(result, "nodes")
    assert set(nodes.keys()) == {"entity.shop.customer", "entity.shop.orders"}
    for node in nodes.values():
        assert isinstance(node, manifest_types.Node)

    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert isinstance(fks[0], manifest_types.ForeignKey)

    # Other nested constraints are rebuilt as their dataclasses too.
    assert isinstance(field(orders, "primary_key"), manifest_types.KeyConstraint)
    assert all(isinstance(c, manifest_types.Check) for c in field(orders, "checks"))
    assert all(isinstance(i, manifest_types.Index) for i in field(orders, "indexes"))
    assert all(isinstance(g, manifest_types.Grant) for g in field(orders, "grants"))
    assert all(isinstance(c, manifest_types.Column) for c in field(orders, "columns"))

    status = [c for c in field(orders, "columns") if field(c, "name") == "status"][0]
    assert field(status, "accepted_values") == ["a", "b"]
    assert field(status, "meta") == {"x": 1}