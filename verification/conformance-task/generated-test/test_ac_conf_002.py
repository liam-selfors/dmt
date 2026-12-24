# hotdocs-criterion: sha256:94368837097dee2c35ed56cc917ba6015b6c4e6250339cfa1e39369c7ec4477d
import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CUSTOMER = "entity.dmt_conformance.cf_customer"
ORDER = "entity.dmt_conformance.cf_order"
NOTE = "entity.dmt_conformance.cf_note"


def _columns(node):
    out = []
    for c in field(node, "columns"):
        out.append(
            (
                field(c, "name"),
                field(c, "type"),
                field(c, "nullable"),
                field(c, "default"),
                bool(field(c, "identity")),
            )
        )
    return out


def test_ac_conf_002_reference_manifest():
    manifest = conformance_task.reference_manifest("s1", "p", "t", "duckdb")
    nodes = field(manifest, "nodes")

    entity_ids = set()
    for uid, node in nodes.items():
        if field(node, "resource_type") == "entity":
            entity_ids.add(uid)
    assert entity_ids == {CUSTOMER, ORDER, NOTE}

    for uid in (CUSTOMER, ORDER, NOTE):
        node = nodes[uid]
        assert field(node, "unique_id") == uid
        assert field(node, "schema") == "s1"

    customer = nodes[CUSTOMER]
    order = nodes[ORDER]
    note = nodes[NOTE]

    assert field(customer, "name") == "cf_customer"
    assert field(order, "name") == "cf_order"
    assert field(note, "name") == "cf_note"

    fk_names = [field(fk, "name") for fk in field(order, "foreign_keys")]
    assert "fk_cf_order_cf_customer" in fk_names

    checks = [
        (field(ck, "name"), field(ck, "expression"))
        for ck in field(order, "checks")
    ]
    assert checks == [
        ("ck_cf_order_1", "amount >= 0"),
        ("ck_cf_order_2", "amount is null or amount <= 1000000000"),
    ]

    assert _columns(customer) == [
        ("id", "bigint", False, None, True),
        ("email", "string(320)", False, None, False),
        ("status", "string(10)", True, "'new'", False),
        ("created_at", "timestamp_tz", True, None, False),
    ]
    assert _columns(order) == [
        ("id", "bigint", False, None, False),
        ("customer_id", "bigint", False, None, False),
        ("amount", "decimal(12,2)", True, None, False),
    ]
    assert _columns(note) == [
        ("id", "integer", False, None, False),
        ("body", "string", True, None, False),
    ]