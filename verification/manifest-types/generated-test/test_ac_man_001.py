# hotdocs-criterion: sha256:e09977bc4240d9e2a1832835ba56f4d27197ad341a1858fba4c311660cab2a07
import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_manifest():
    mt = manifest_types

    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="Orders placed by customers",
        subject_area="sales",
        tags=["core"],
        owner="data-team",
        meta={"x": 1},
        columns=[
            mt.Column(
                name="order_id",
                type="bigint",
                nullable=False,
                default=None,
                identity=True,
                description="Order id",
                classification=None,
                tags=[],
                accepted_values=None,
                meta={},
                renamed_from=None,
            ),
            mt.Column(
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
            mt.Column(
                name="status",
                type="varchar(10)",
                nullable=True,
                default=None,
                identity=False,
                description="",
                classification="internal",
                tags=["enum"],
                accepted_values=["a", "b"],
                meta={"x": 1},
                renamed_from=None,
            ),
            mt.Column(
                name="amount",
                type="decimal(18,2)",
                nullable=False,
                default="0",
                identity=False,
                description="",
                classification=None,
                tags=[],
                accepted_values=None,
                meta={},
                renamed_from=None,
            ),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
        unique_keys=[],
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
            mt.Index(
                name="ix_orders_customer_id", columns=["customer_id"], unique=False
            )
        ],
        physical={},
        grants=[mt.Grant(privilege="select", to=["analyst"])],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )

    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(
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
        primary_key=mt.KeyConstraint(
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

    return mt.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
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


def test_ac_man_001_round_trip_rebuilds_dataclasses():
    m = _build_manifest()

    d = manifest_types.manifest_to_dict(m)
    result = manifest_types.manifest_from_dict(d)

    assert result == m
    assert isinstance(result, manifest_types.Manifest)

    nodes = field(result, "nodes")
    assert set(nodes.keys()) == {"entity.shop.customer", "entity.shop.orders"}
    for node in nodes.values():
        assert isinstance(node, manifest_types.Node)

    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert isinstance(fks[0], manifest_types.ForeignKey)

    assert isinstance(field(orders, "primary_key"), manifest_types.KeyConstraint)
    assert isinstance(field(orders, "checks")[0], manifest_types.Check)
    assert isinstance(field(orders, "indexes")[0], manifest_types.Index)
    assert isinstance(field(orders, "grants")[0], manifest_types.Grant)
    for col in field(orders, "columns"):
        assert isinstance(col, manifest_types.Column)

    status = [c for c in field(orders, "columns") if field(c, "name") == "status"][0]
    assert field(status, "accepted_values") == ["a", "b"]
    assert field(status, "meta") == {"x": 1}

    # json.dumps of the serialized manifest succeeds
    text = json.dumps(manifest_types.manifest_to_dict(m))
    assert isinstance(text, str)