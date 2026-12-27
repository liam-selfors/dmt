# hotdocs-criterion: sha256:ca757e6797b472da66e77afc2dea9c6618233d31c89c7d6e00e0f141e6cda8a0
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def column_row(schema, table, name, position, data_type, enum_labels=None, generated=None):
    return {
        "table_schema": schema,
        "table_name": table,
        "column_name": name,
        "ordinal_position": position,
        "data_type": data_type,
        "is_nullable": "YES",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
        "enum_labels": enum_labels,
        "generated": generated,
    }


def table_row(schema, table):
    return {"table_schema": schema, "table_name": table, "comment": None}


def find_node(catalog, schema, name):
    nodes = field(catalog, "nodes")
    found = []
    for node in nodes.values():
        node_schema = field(node, "schema")
        node_name = field(node, "name")
        if (
            node_schema is not None
            and node_name is not None
            and node_schema.casefold() == schema.casefold()
            and node_name.casefold() == name.casefold()
        ):
            found.append(node)
    assert len(found) == 1, (schema, name, list(nodes.keys()))
    return found[0]


def entries(value):
    return [
        {
            "kind": field(e, "kind"),
            "name": field(e, "name"),
            "reason": field(e, "reason"),
        }
        for e in value
    ]


def meta_of(node):
    meta = field(node, "meta")
    return meta if meta is not None else {}


def test_columns_that_cant_be_modelled_are_listed():
    cols = [
        ("id", "integer", None, None),
        ("Ref", "integer", None, None),
        ("REF", "integer", None, None),
        ("unit price", "integer", None, None),
        ("ip", "inet", None, None),
        ("big", "numeric(50,2)", None, None),
        ("place", "geography", None, None),
        ("twice", "integer", None, "(id * 2)"),
        ("mood", "shop.mood", ["ok"], None),
        ("empty_mood", "shop.nothing", [], None),
    ]
    rows = {
        "tables": [table_row("shop", "item")],
        "columns": [
            column_row("shop", "item", name, i + 1, dt, enum_labels=labels, generated=gen)
            for i, (name, dt, labels, gen) in enumerate(cols)
        ],
    }
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    node = find_node(catalog, "shop", "item")

    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == [c[0] for c in cols]

    meta = meta_of(node)
    assert "unmodelled" in meta
    assert entries(meta["unmodelled"]) == [
        {"kind": "column", "name": "REF", "reason": "its name differs only in case from Ref"},
        {"kind": "column", "name": "unit price", "reason": "its name can't be used in a model"},
        {"kind": "column", "name": "ip", "reason": "type inet can't be modelled yet"},
        {"kind": "column", "name": "big", "reason": "type numeric(50,2) can't be modelled yet"},
        {"kind": "column", "name": "place", "reason": "type geography can't be modelled yet"},
        {"kind": "column", "name": "twice", "reason": "a generated column can't be modelled yet"},
        {"kind": "column", "name": "empty_mood", "reason": "type shop.nothing can't be modelled yet"},
    ]


def test_tables_that_cant_be_modelled_are_listed():
    rows = {
        "tables": [
            table_row("shop", "ok"),
            table_row("my-shop", "t"),
            table_row("shop", "Order Line"),
            table_row("shop", "only"),
        ],
        "columns": [
            column_row("shop", "ok", "id", 1, "integer"),
            column_row("my-shop", "t", "id", 1, "integer"),
            column_row("shop", "Order Line", "id", 1, "integer"),
            column_row("shop", "only", "ip", 1, "inet"),
        ],
    }
    catalog = dialect_core.BaseDialect().build_catalog(rows)

    ok = find_node(catalog, "shop", "ok")
    assert "unmodelled" not in meta_of(ok)

    t = find_node(catalog, "my-shop", "t")
    assert entries(meta_of(t)["unmodelled"]) == [
        {"kind": "table", "name": "t", "reason": "its schema's name can't be written in a model file"},
    ]

    order_line = find_node(catalog, "shop", "Order Line")
    assert entries(meta_of(order_line)["unmodelled"]) == [
        {"kind": "table", "name": "Order Line", "reason": "its name can't be used in a model"},
    ]

    only = find_node(catalog, "shop", "only")
    assert entries(meta_of(only)["unmodelled"]) == [
        {"kind": "table", "name": "only", "reason": "none of its columns can be modelled"},
        {"kind": "column", "name": "ip", "reason": "type inet can't be modelled yet"},
    ]