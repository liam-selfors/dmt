# hotdocs-criterion: sha256:555b11d018b44d3b0c0ad31e4bdb7fed90587555c6e6c38cdd531a51348f7b20
"""AC-LAY-001: node_size returns (240, 36 + 18 * k) for each column_mode."""

import erd_layout


def _column(name, *, pk=False, fk=False, unique=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": not pk,
        "pk": pk,
        "fk": fk,
        "unique": unique,
        "description": "",
        "classification": None,
    }


def _node():
    return {
        "id": "entity.shop.orders",
        "name": "orders",
        "schema": "core",
        "database": None,
        "package": "shop",
        "resource_type": "entity",
        "relation_key": "core.orders",
        "subject_area": "sales",
        "tags": [],
        "owner": None,
        "description": "",
        "columns": [
            _column("id", pk=True),
            _column("customer_id", fk=True),
            _column("note"),
            _column("flag", unique=True),
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def _as_pair(result):
    return tuple(int(v) for v in result)


def test_ac_lay_001_node_size_per_column_mode():
    node = _node()

    all_size = erd_layout.node_size(node, "all")
    keys_size = erd_layout.node_size(node, "keys")
    none_size = erd_layout.node_size(node, "none")

    assert _as_pair(all_size) == (240, 108)
    assert _as_pair(keys_size) == (240, 90)
    assert _as_pair(none_size) == (240, 36)
    assert len(tuple(all_size)) == 2
    assert len(tuple(keys_size)) == 2
    assert len(tuple(none_size)) == 2