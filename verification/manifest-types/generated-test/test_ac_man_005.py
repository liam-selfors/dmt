# hotdocs-criterion: sha256:a43a9dea83bf189e92b80b0622dc31d4397031d8a4752ec8acea921a3bbb2dc8
"""AC-MAN-005: relation_key lowercases schema.name, prefixed by database when set."""

import manifest_types


def _node(**kwargs):
    base = {
        "unique_id": "entity.shop.orders",
        "resource_type": "entity",
        "package": "shop",
        "name": "Orders",
        "schema": "Core",
    }
    base.update(kwargs)
    return manifest_types.Node(**base)


def test_ac_man_005_relation_key_without_and_with_database():
    without_db = _node()
    with_db = _node(database="DW")

    assert without_db.database is None

    key_without = manifest_types.relation_key(without_db)
    key_with = manifest_types.relation_key(with_db)

    assert key_without == "core.orders"
    assert key_with == "dw.core.orders"