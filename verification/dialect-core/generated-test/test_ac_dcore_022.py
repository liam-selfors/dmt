# hotdocs-criterion: sha256:515a5cd73f0b0ba7f260b5cb82d9dc5bc747e93b8b44b1de562e43f049a65fed
"""AC-DCORE-022: build_catalog sets default_printed to the stripped,
un-normalized column_default (None when null), alongside the normalized
default (R-DCORE-014)."""

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column_row(name, position, data_type, default):
    return {
        "table_schema": "core",
        "table_name": "t",
        "column_name": name,
        "ordinal_position": position,
        "data_type": data_type,
        "is_nullable": "YES",
        "column_default": default,
        "comment": None,
        "is_identity": "NO",
    }


RAW_DEFAULTS = {
    "d": "  ('2020-01-01'::date + 1) ",
    "s": "'a'::text",
    "n": None,
}

EXPECTED_PRINTED = {
    "d": "('2020-01-01'::date + 1)",
    "s": "'a'::text",
    "n": None,
}


def _rows():
    return {
        "tables": [{"table_schema": "core", "table_name": "t", "comment": None}],
        "columns": [
            _column_row("d", 1, "DATE", RAW_DEFAULTS["d"]),
            _column_row("s", 2, "VARCHAR", RAW_DEFAULTS["s"]),
            _column_row("n", 3, "INTEGER", RAW_DEFAULTS["n"]),
        ],
    }


def _table_node(catalog):
    nodes = field(catalog, "nodes")
    assert len(nodes) == 1, nodes
    node = list(nodes.values())[0]
    assert field(node, "name") == "t"
    assert str(field(node, "schema")).lower() == "core"
    return node


def test_default_printed_is_stripped_and_not_normalized():
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(_rows())
    node = _table_node(catalog)
    columns = {field(c, "name"): c for c in field(node, "columns")}
    assert set(columns) == {"d", "s", "n"}

    for name, expected in EXPECTED_PRINTED.items():
        column = columns[name]
        assert field(column, "default_printed") == expected, name


def test_default_is_normalize_default_of_each_value():
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(_rows())
    node = _table_node(catalog)
    columns = {field(c, "name"): c for c in field(node, "columns")}

    reference = dialect_core.BaseDialect()
    for name, raw in RAW_DEFAULTS.items():
        expected = reference.normalize_default(raw)
        assert field(columns[name], "default") == expected, name

    assert field(columns["n"], "default") is None
    assert field(columns["n"], "default_printed") is None