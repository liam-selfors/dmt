# hotdocs-criterion: sha256:5b062938bc0251bb59b8a971ac599ea71ea80aa3c16791f911325a03371eb613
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


def test_ac_lay_001_node_size_per_column_mode():
    node = _node()
    assert tuple(erd_layout.node_size(node, "all")) == (240, 108)
    assert tuple(erd_layout.node_size(node, "keys")) == (240, 90)
    assert tuple(erd_layout.node_size(node, "none")) == (240, 36)