# hotdocs-criterion: sha256:4027acd09d517af12b58c74cb7e1b4f690a6ef75236f19f7223974cceac25a99
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column_row(name, position, default):
    return {
        "table_schema": "core",
        "table_name": "t",
        "column_name": name,
        "ordinal_position": position,
        "data_type": "VARCHAR(20)",
        "is_nullable": "YES",
        "column_default": default,
        "comment": None,
        "is_identity": "NO",
    }


def test_ac_dcore_022_default_printed_is_trimmed_not_normalized():
    raw_defaults = ["  ('2020-01-01'::date + 1) ", "'a'::text", None]
    rows = {
        "tables": [{"table_schema": "core", "table_name": "t", "comment": None}],
        "columns": [
            _column_row("c1", 1, raw_defaults[0]),
            _column_row("c2", 2, raw_defaults[1]),
            _column_row("c3", 3, raw_defaults[2]),
        ],
    }

    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(rows)

    nodes = field(catalog, "nodes")
    matching = [
        n for n in nodes.values()
        if str(field(n, "name")).lower() == "t"
        and str(field(n, "schema")).lower() == "core"
    ]
    assert len(matching) == 1
    node = matching[0]

    columns = {field(c, "name"): c for c in field(node, "columns")}
    assert set(columns) == {"c1", "c2", "c3"}

    expected_printed = {
        "c1": "('2020-01-01'::date + 1)",
        "c2": "'a'::text",
        "c3": None,
    }
    raw_by_name = {"c1": raw_defaults[0], "c2": raw_defaults[1], "c3": raw_defaults[2]}

    for name, printed in expected_printed.items():
        col = columns[name]
        assert field(col, "default_printed") == printed
        expected_default = dialect_core.BaseDialect().normalize_default(raw_by_name[name])
        assert field(col, "default") == expected_default

    assert field(columns["c3"], "default") is None