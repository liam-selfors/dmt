# hotdocs-criterion: sha256:0403e3cdc6ff0c4e944d0abc407e112afa51e3aec17bedf8ac2c1cd9ddf68edb
import erd_layout


def _column(name, pk=False, fk=False, unique=False):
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


def test_ac_lay_001_node_size_by_column_mode():
    node = _node()

    size_all = erd_layout.node_size(node, "all")
    size_keys = erd_layout.node_size(node, "keys")
    size_none = erd_layout.node_size(node, "none")

    assert tuple(size_all) == (240, 108)
    assert tuple(size_keys) == (240, 90)
    assert tuple(size_none) == (240, 36)