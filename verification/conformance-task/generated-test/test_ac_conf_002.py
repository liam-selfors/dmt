# hotdocs-criterion: sha256:94368837097dee2c35ed56cc917ba6015b6c4e6250339cfa1e39369c7ec4477d
"""AC-CONF-002: reference_manifest returns the reference model with the given schema and names."""

import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _nodes(manifest):
    nodes = field(manifest, "nodes")
    return dict(nodes)


def _columns(node):
    result = []
    for c in field(node, "columns"):
        result.append(
            (
                field(c, "name"),
                field(c, "type"),
                field(c, "nullable"),
                field(c, "default"),
                bool(field(c, "identity")),
            )
        )
    return result


CUSTOMER = "entity.dmt_conformance.cf_customer"
ORDER = "entity.dmt_conformance.cf_order"
NOTE = "entity.dmt_conformance.cf_note"


def _manifest():
    return conformance_task.reference_manifest("s1", "p", "t", "duckdb")


def test_entities_in_schema():
    manifest = _manifest()
    nodes = _nodes(manifest)
    assert set(nodes.keys()) == {CUSTOMER, ORDER, NOTE}
    for uid, name in ((CUSTOMER, "cf_customer"), (ORDER, "cf_order"), (NOTE, "cf_note")):
        node = nodes[uid]
        assert field(node, "unique_id") == uid
        assert field(node, "name") == name
        assert field(node, "schema") == "s1"
        assert field(node, "package") == "dmt_conformance"
        assert field(node, "resource_type") == "entity"


def test_manifest_names():
    manifest = _manifest()
    assert field(manifest, "project_name") == "p"
    assert field(manifest, "target_name") == "t"
    assert field(manifest, "adapter_type") == "duckdb"


def test_cf_order_foreign_key_and_checks():
    nodes = _nodes(_manifest())
    order = nodes[ORDER]
    fks = list(field(order, "foreign_keys"))
    assert [field(fk, "name") for fk in fks] == ["fk_cf_order_cf_customer"]
    fk = fks[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == CUSTOMER
    assert list(field(fk, "referenced_columns")) == ["id"]

    checks = [(field(c, "name"), field(c, "expression")) for c in field(order, "checks")]
    assert checks == [
        ("ck_cf_order_1", "amount >= 0"),
        ("ck_cf_order_2", "amount is null or amount <= 1000000000"),
    ]


def test_cf_customer_columns():
    nodes = _nodes(_manifest())
    assert _columns(nodes[CUSTOMER]) == [
        ("id", "bigint", False, None, True),
        ("email", "string(320)", False, None, False),
        ("status", "string(10)", True, "'new'", False),
        ("created_at", "timestamp_tz", True, None, False),
    ]


def test_cf_order_columns():
    nodes = _nodes(_manifest())
    assert _columns(nodes[ORDER]) == [
        ("id", "bigint", False, None, False),
        ("customer_id", "bigint", False, None, False),
        ("amount", "decimal(12,2)", True, None, False),
    ]


def test_cf_note_columns():
    nodes = _nodes(_manifest())
    assert _columns(nodes[NOTE]) == [
        ("id", "integer", False, None, False),
        ("body", "string", True, None, False),
    ]