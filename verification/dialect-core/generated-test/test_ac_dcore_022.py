# hotdocs-criterion: sha256:cd93c555ff4221ae96b128cc4efbba492c260d310feafceebe639334bbfe9a15
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rows():
    return {
        "tables": [
            {"table_schema": "core", "table_name": "t", "comment": None},
        ],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "t",
                "column_name": "d",
                "ordinal_position": 1,
                "data_type": "DATE",
                "is_nullable": "YES",
                "column_default": "  ('2020-01-01'::date + 1) ",
                "comment": None,
                "is_identity": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "t",
                "column_name": "s",
                "ordinal_position": 2,
                "data_type": "VARCHAR",
                "is_nullable": "YES",
                "column_default": "'a'::text",
                "comment": None,
                "is_identity": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "t",
                "column_name": "n",
                "ordinal_position": 3,
                "data_type": "INTEGER",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
        ],
    }


def _find_table(catalog):
    nodes = field(catalog, "nodes")
    items = list(nodes.values()) if isinstance(nodes, dict) else list(nodes)
    matches = [
        n for n in items
        if str(field(n, "name")).lower() == "t"
        and str(field(n, "schema")).lower() == "core"
    ]
    assert len(matches) == 1, matches
    return matches[0]


def test_ac_dcore_022_default_printed_kept_as_printed():
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(_rows())
    node = _find_table(catalog)
    columns = field(node, "columns")
    by_name = {str(field(c, "name")).lower(): c for c in columns}
    assert set(by_name) == {"d", "s", "n"}

    raws = {
        "d": "  ('2020-01-01'::date + 1) ",
        "s": "'a'::text",
        "n": None,
    }
    expected_printed = {
        "d": "('2020-01-01'::date + 1)",
        "s": "'a'::text",
        "n": None,
    }

    for name in ("d", "s", "n"):
        col = by_name[name]
        assert field(col, "default_printed") == expected_printed[name], name
        expected_default = dialect_core.BaseDialect().normalize_default(raws[name])
        assert field(col, "default") == expected_default, name

    # Ordered by ordinal_position
    assert [str(field(c, "name")).lower() for c in columns] == ["d", "s", "n"]