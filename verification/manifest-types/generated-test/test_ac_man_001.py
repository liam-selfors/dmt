# hotdocs-criterion: sha256:495dac5a8375fa9784261c443902de6d32f34892191bb920e7f35903f3d30f4e
"""AC-MAN-001: manifest_to_dict / manifest_from_dict round-trip (R-MAN-001)."""

import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _assert_plain_json(value, path="$"):
    if value is None or isinstance(value, (bool, int, float, str)):
        return
    if isinstance(value, list):
        for i, item in enumerate(value):
            _assert_plain_json(item, path + "[" + str(i) + "]")
        return
    if isinstance(value, dict):
        for k, v in value.items():
            assert isinstance(k, str), "non-str key at " + path + ": " + repr(k)
            _assert_plain_json(v, path + "." + k)
        return
    raise AssertionError("non-JSON value at " + path + ": " + repr(type(value)))


def _build_manifest():
    mt = manifest_types

    customer_id_col = mt.Column(
        name="customer_id",
        type="bigint",
        nullable=False,
    )
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[customer_id_col],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
        original_file_path="models/customer.yml",
    )

    order_id_col = mt.Column(name="order_id", type="bigint", nullable=False)
    order_customer_col = mt.Column(name="customer_id", type="bigint", nullable=False)
    status_col = mt.Column(
        name="status",
        type="varchar(10)",
        accepted_values=["a", "b"],
        meta={"x": 1},
    )
    amount_col = mt.Column(name="amount", type="decimal(10,2)")

    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[order_id_col, order_customer_col, status_col, amount_col],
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
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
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


def test_ac_man_001_round_trip_rebuilds_dataclasses_and_is_json_serializable():
    m = _build_manifest()

    d = manifest_types.manifest_to_dict(m)
    assert isinstance(d, dict)
    _assert_plain_json(d)

    result = manifest_types.manifest_from_dict(d)

    # The result equals m.
    assert result == m

    # Its nodes are Node instances.
    nodes = field(result, "nodes")
    assert isinstance(nodes, dict)
    assert set(nodes.keys()) == {"entity.shop.customer", "entity.shop.orders"}
    for node in nodes.values():
        assert isinstance(node, manifest_types.Node)

    # Its foreign key is a ForeignKey instance (and other constraints rebuilt).
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert isinstance(fks[0], manifest_types.ForeignKey)
    assert isinstance(field(orders, "primary_key"), manifest_types.KeyConstraint)
    assert isinstance(field(orders, "checks")[0], manifest_types.Check)
    assert isinstance(field(orders, "indexes")[0], manifest_types.Index)
    assert isinstance(field(orders, "grants")[0], manifest_types.Grant)
    cols = field(orders, "columns")
    for col in cols:
        assert isinstance(col, manifest_types.Column)
    status = [c for c in cols if field(c, "name") == "status"][0]
    assert field(status, "accepted_values") == ["a", "b"]
    assert field(status, "meta") == {"x": 1}

    # json.dumps(manifest_to_dict(m)) succeeds.
    text = json.dumps(manifest_types.manifest_to_dict(m))
    assert isinstance(text, str)
    assert json.loads(text) == d