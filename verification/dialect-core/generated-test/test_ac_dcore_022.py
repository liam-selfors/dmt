# hotdocs-criterion: sha256:6d38a87692dcf6e6326fb4228c56bef44826632bbb94609f29a8f383ec1c148c
"""AC-DCORE-022: build_catalog sets default_printed (whitespace-stripped,
never normalized, None when null) alongside the normalized default."""

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


RAW_DEFAULTS = ["  ('2020-01-01'::date + 1) ", "'a'::text", None]
EXPECTED_PRINTED = ["('2020-01-01'::date + 1)", "'a'::text", None]


def _rows():
    data_types = ["DATE", "VARCHAR", "INTEGER"]
    columns = []
    for i, (raw, dtype) in enumerate(zip(RAW_DEFAULTS, data_types), start=1):
        columns.append(
            {
                "table_schema": "core",
                "table_name": "t",
                "column_name": "c" + str(i),
                "ordinal_position": i,
                "data_type": dtype,
                "is_nullable": "YES",
                "column_default": raw,
                "comment": None,
                "is_identity": "NO",
            }
        )
    return {
        "tables": [{"table_schema": "core", "table_name": "t", "comment": None}],
        "columns": columns,
    }


def _find_table(catalog):
    nodes = field(catalog, "nodes")
    matches = [
        n
        for n in nodes.values()
        if str(field(n, "name")).lower() == "t"
        and str(field(n, "schema")).lower() == "core"
    ]
    assert len(matches) == 1, "expected exactly one node for core.t"
    return matches[0]


def test_default_printed_is_stripped_raw_and_default_is_normalized():
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(_rows())
    node = _find_table(catalog)
    columns = list(field(node, "columns"))
    assert [field(c, "name").lower() for c in columns] == ["c1", "c2", "c3"]

    printed = [field(c, "default_printed") for c in columns]
    assert printed == EXPECTED_PRINTED

    expected_defaults = [dialect.normalize_default(raw) for raw in RAW_DEFAULTS]
    defaults = [field(c, "default") for c in columns]
    assert defaults == expected_defaults
    assert defaults[2] is None
    assert printed[2] is None