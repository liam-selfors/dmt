# hotdocs-criterion: sha256:e4d0e53606a5c9b1a7d9bdc7cbcfde62b95c97edbad5a4a0064921be30967504
import erd_layout


def _column(name, type_, pk=False, fk=False, unique=False, nullable=True):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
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
            _column("id", "bigint", pk=True, nullable=False),
            _column("customer_id", "bigint", fk=True, nullable=False),
            _column("note", "text"),
            _column("flag", "text", unique=True),
        ],
        "change": None,
        "dbt": {"sources": [], "models": []},
    }


def test_ac_lay_001_node_size_per_column_mode():
    node = _node()

    size_all = erd_layout.node_size(node, "all")
    size_keys = erd_layout.node_size(node, "keys")
    size_none = erd_layout.node_size(node, "none")

    assert tuple(size_all) == (240, 108)
    assert tuple(size_keys) == (240, 90)
    assert tuple(size_none) == (240, 36)


def test_ac_lay_001_node_size_matches_formula():
    node = _node()
    expected_counts = {"all": 4, "keys": 3, "none": 0}
    for mode, k in expected_counts.items():
        result = tuple(erd_layout.node_size(node, mode))
        assert len(result) == 2
        width, height = result
        assert width == 240
        assert height == 36 + 18 * k
        assert isinstance(width, int)
        assert isinstance(height, int)