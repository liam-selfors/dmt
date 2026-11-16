import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_, **kw):
    args = dict(
        name=name,
        type=type_,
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
    args.update(kw)
    return manifest_types.Column(**args)


def _node(unique_id, name, **kw):
    args = dict(
        unique_id=unique_id,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/%s.yml" % name,
    )
    args.update(kw)
    return manifest_types.Node(**args)


def _build_manifest():
    customer = _node(
        "entity.shop.customer",
        "customer",
        columns=[_column("customer_id", "bigint")],
        primary_key=manifest_types.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
    )
    orders = _node(
        "entity.shop.orders",
        "orders",
        columns=[
            _column("order_id", "bigint"),
            _column("customer_id", "bigint"),
            _column("amount", "decimal(18,2)", nullable=True),
            _column(
                "status",
                "varchar(10)",
                nullable=True,
                accepted_values=["a", "b"],
                meta={"x": 1},
            ),
        ],
        primary_key=manifest_types.KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
        foreign_keys=[
            manifest_types.ForeignKey(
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
            manifest_types.Check(
                name="ck_orders_1", expression="amount >= 0", enforcement="auto"
            )
        ],
        indexes=[
            manifest_types.Index(
                name="ix_orders_customer_id", columns=["customer_id"], unique=False
            )
        ],
        grants=[manifest_types.Grant(privilege="select", to=["analyst"])],
    )
    return manifest_types.Manifest(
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


def test_manifest_round_trip_rebuilds_dataclasses_and_is_json_serializable():
    m = _build_manifest()

    d = manifest_types.manifest_to_dict(m)
    assert isinstance(d, dict)

    # json.dumps of the dict must succeed (plain JSON types only)
    text = json.dumps(d)
    assert isinstance(text, str)

    # Top-level and node keys match the documented shapes
    assert set(d.keys()) == {
        "metadata",
        "project_name",
        "target_name",
        "adapter_type",
        "defaults",
        "nodes",
    }
    assert set(d["nodes"].keys()) == {"entity.shop.customer", "entity.shop.orders"}

    result = manifest_types.manifest_from_dict(manifest_types.manifest_to_dict(m))

    assert result == m
    assert isinstance(result, manifest_types.Manifest)

    nodes = field(result, "nodes")
    assert len(nodes) == 2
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