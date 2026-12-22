# hotdocs-criterion: sha256:f53fbe803d263a45eeefe29c238dd6583aae8067a9b03d6e1c730e3b42828cd6
import manifest_types


def _node(**kwargs):
    base = {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "orders",
        "database": None,
        "schema": "core",
        "original_file_path": "models/orders.yml",
    }
    base.update(kwargs)
    return manifest_types.Node(**base)


def test_ac_man_005_relation_key_without_database():
    n = _node(schema="Core", name="Orders", database=None)
    assert manifest_types.relation_key(n) == "core.orders"


def test_ac_man_005_relation_key_with_database():
    n = _node(database="DW", schema="Core", name="Orders")
    assert manifest_types.relation_key(n) == "dw.core.orders"


def test_ac_man_005_both_results():
    a = _node(schema="Core", name="Orders", database=None)
    b = _node(database="DW", schema="Core", name="Orders")
    results = [manifest_types.relation_key(a), manifest_types.relation_key(b)]
    assert results == ["core.orders", "dw.core.orders"]