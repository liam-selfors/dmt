# hotdocs-criterion: sha256:61d4b01dbf4efd1c3fb7055965a76a26c06ef15553e83a7605db6ef0851eca4b
import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
    m = conformance_task.reference_manifest("s1", "p", "t", "duckdb")
    nodes = field(m, "nodes")

    cust_id = "entity.dmt_conformance.cf_customer"
    order_id = "entity.dmt_conformance.cf_order"
    note_id = "entity.dmt_conformance.cf_note"

    assert set(nodes.keys()) == {cust_id, order_id, note_id}

    for uid in (cust_id, order_id, note_id):
        node = nodes[uid]
        assert field(node, "schema") == "s1"
        assert field(node, "unique_id") == uid

    cust = nodes[cust_id]
    order = nodes[order_id]
    note = nodes[note_id]

    fk_names = [field(fk, "name") for fk in field(order, "foreign_keys")]
    assert fk_names == ["fk_cf_order_cf_customer"]

    checks = [(field(c, "name"), field(c, "expression")) for c in field(order, "checks")]
    assert checks == [
        ("ck_cf_order_1", "amount >= 0"),
        ("ck_cf_order_2", "amount is null or amount <= 1000000000"),
    ]

    assert _columns(cust) == [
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