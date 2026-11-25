# hotdocs-criterion: sha256:f0aedf41620757d66694709163cf9ecb372515f6d044c273953ef2032a65908e
import conformance_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CUSTOMER = "entity.dmt_conformance.cf_customer"
ORDER = "entity.dmt_conformance.cf_order"
NOTE = "entity.dmt_conformance.cf_note"


def column_summary(node):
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


def test_reference_manifest_entities_constraints_and_columns():
    manifest = conformance_task.reference_manifest("s1", "p", "t", "duckdb")

    assert field(manifest, "project_name") == "p"
    assert field(manifest, "target_name") == "t"
    assert field(manifest, "adapter_type") == "duckdb"

    nodes = field(manifest, "nodes")
    assert set(nodes.keys()) == {CUSTOMER, ORDER, NOTE}

    for uid in (CUSTOMER, ORDER, NOTE):
        node = nodes[uid]
        assert field(node, "schema") == "s1"
        assert field(node, "unique_id") == uid

    order = nodes[ORDER]
    fk_names = [field(fk, "name") for fk in field(order, "foreign_keys")]
    assert "fk_cf_order_cf_customer" in fk_names

    checks = {field(ck, "name"): field(ck, "expression") for ck in field(order, "checks")}
    assert "ck_cf_order_1" in checks
    assert checks["ck_cf_order_1"] == "amount >= 0"

    assert column_summary(nodes[CUSTOMER]) == [
        ("id", "bigint", False, None, True),
        ("email", "string(320)", False, None, False),
        ("status", "string(10)", True, "'new'", False),
        ("created_at", "timestamp_tz", True, None, False),
    ]
    assert column_summary(order) == [
        ("id", "bigint", False, None, False),
        ("customer_id", "bigint", False, None, False),
        ("amount", "decimal(12,2)", True, None, False),
    ]
    assert column_summary(nodes[NOTE]) == [
        ("id", "integer", False, None, False),
        ("body", "string", True, None, False),
    ]