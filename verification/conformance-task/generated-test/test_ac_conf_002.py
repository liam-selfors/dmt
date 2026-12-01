# hotdocs-criterion: sha256:d9ac99946bed28dfcde499383bcfd71b0a24a296d9dead96e36211f7bdb9c473
import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UID_CUSTOMER = "entity.dmt_conformance.cf_customer"
UID_ORDER = "entity.dmt_conformance.cf_order"
UID_NOTE = "entity.dmt_conformance.cf_note"


def _manifest():
    return conformance_task.reference_manifest("s1", "p", "t", "duckdb")


def _columns(node):
    cols = field(node, "columns")
    return [
        (
            field(c, "name"),
            field(c, "type"),
            field(c, "nullable"),
            field(c, "default"),
            field(c, "identity"),
        )
        for c in cols
    ]


def test_ac_conf_002_entities_in_schema():
    m = _manifest()
    nodes = field(m, "nodes")
    assert set(nodes.keys()) == {UID_CUSTOMER, UID_ORDER, UID_NOTE}
    for uid, name in (
        (UID_CUSTOMER, "cf_customer"),
        (UID_ORDER, "cf_order"),
        (UID_NOTE, "cf_note"),
    ):
        node = nodes[uid]
        assert field(node, "schema") == "s1"
        assert field(node, "name") == name
        assert field(node, "package") == "dmt_conformance"


def test_ac_conf_002_order_foreign_key_and_check():
    m = _manifest()
    order = field(m, "nodes")[UID_ORDER]
    fks = field(order, "foreign_keys")
    fk_names = [field(fk, "name") for fk in fks]
    assert "fk_cf_order_cf_customer" in fk_names
    fk = next(f for f in fks if field(f, "name") == "fk_cf_order_cf_customer")
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == UID_CUSTOMER
    assert list(field(fk, "referenced_columns")) == ["id"]

    checks = field(order, "checks")
    check_map = {field(c, "name"): field(c, "expression") for c in checks}
    assert "ck_cf_order_1" in check_map
    assert check_map["ck_cf_order_1"] == "amount >= 0"


def test_ac_conf_002_customer_columns():
    m = _manifest()
    node = field(m, "nodes")[UID_CUSTOMER]
    assert _columns(node) == [
        ("id", "bigint", False, None, True),
        ("email", "string(320)", False, None, False),
        ("status", "string(10)", True, "'new'", False),
        ("created_at", "timestamp_tz", True, None, False),
    ]


def test_ac_conf_002_order_columns():
    m = _manifest()
    node = field(m, "nodes")[UID_ORDER]
    assert _columns(node) == [
        ("id", "bigint", False, None, False),
        ("customer_id", "bigint", False, None, False),
        ("amount", "decimal(12,2)", True, None, False),
    ]


def test_ac_conf_002_note_columns():
    m = _manifest()
    node = field(m, "nodes")[UID_NOTE]
    assert _columns(node) == [
        ("id", "integer", False, None, False),
        ("body", "string", True, None, False),
    ]