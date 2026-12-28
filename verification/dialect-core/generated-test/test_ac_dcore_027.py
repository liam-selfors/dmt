# hotdocs-criterion: sha256:d57c7ac8c3ae6b8749ec85cfbf27e3e099bc75084743a7aace73ef91044b691c
import copy

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VIEWS_ROWS = [
    {"table_schema": "shop", "table_name": "open_orders", "kind": "view"},
    {"table_schema": "shop", "table_name": "totals", "kind": "materialized view"},
]

EXPECTED_VIEWS = [
    {"schema": "shop", "name": "open_orders", "kind": "view"},
    {"schema": "shop", "name": "totals", "kind": "materialized view"},
]


def base_rows():
    return {
        "tables": [
            {"table_schema": "shop", "table_name": "orders", "comment": None},
        ],
        "columns": [
            {
                "table_schema": "shop",
                "table_name": "orders",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "integer",
                "is_nullable": "NO",
                "column_default": "nextval('shop.orders_id_seq'::regclass)",
                "comment": None,
                "is_identity": "YES",
                "enum_labels": None,
                "generated": None,
            },
            {
                "table_schema": "shop",
                "table_name": "orders",
                "column_name": "status",
                "ordinal_position": 2,
                "data_type": "shop.order_status",
                "is_nullable": "YES",
                "column_default": "'new'::text",
                "comment": None,
                "is_identity": "NO",
                "enum_labels": ["new", "it's paid", "Shipped"],
                "generated": None,
            },
            {
                "table_schema": "shop",
                "table_name": "orders",
                "column_name": "total",
                "ordinal_position": 3,
                "data_type": "integer",
                "is_nullable": "YES",
                "column_default": "(id * 2)",
                "comment": None,
                "is_identity": "NO",
                "enum_labels": None,
                "generated": " (id * 2) ",
            },
        ],
    }


def the_node(catalog):
    nodes = field(catalog, "nodes")
    matches = [n for n in nodes.values() if field(n, "name") == "orders"]
    assert len(matches) == 1
    return matches[0]


def the_column(node, name):
    matches = [c for c in field(node, "columns") if field(c, "name") == name]
    assert len(matches) == 1, name
    return matches[0]


def meta_of(column):
    meta = field(column, "meta")
    return meta if meta is not None else {}


def test_columns_and_views_platform():
    rows = base_rows()
    rows["views"] = copy.deepcopy(VIEWS_ROWS)
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    node = the_node(catalog)

    id_col = the_column(node, "id")
    assert field(id_col, "identity") is True
    assert field(id_col, "default") is None
    assert field(id_col, "default_printed") == "nextval('shop.orders_id_seq'::regclass)"

    status = the_column(node, "status")
    assert field(status, "type") == "string"
    assert list(field(status, "accepted_values")) == ["new", "it's paid", "Shipped"]
    assert meta_of(status)["enum_type"] == "shop.order_status"
    assert field(status, "default") == "'new'"

    total = the_column(node, "total")
    assert field(total, "default") is None
    assert field(total, "default_printed") is None
    assert field(total, "identity") is False
    assert meta_of(total)["generated"] == "(id * 2)"

    assert field(catalog, "platform") == {"views": EXPECTED_VIEWS}


def test_no_views_rows_gives_no_platform():
    rows = base_rows()
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    assert field(catalog, "platform") is None


def test_empty_views_rows_gives_no_platform():
    rows = base_rows()
    rows["views"] = []
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    assert field(catalog, "platform") is None


def test_views_next_to_postgres_with_schemas_rows():
    rows = base_rows()
    rows["views"] = copy.deepcopy(VIEWS_ROWS)
    rows["schemas"] = [{"schema_name": "shop"}]
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    assert field(catalog, "platform") == {
        "postgres": {"extensions": [], "opclasses": [], "schemas": ["shop"]},
        "views": EXPECTED_VIEWS,
    }