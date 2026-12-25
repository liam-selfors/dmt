# hotdocs-criterion: sha256:2f683c5da80d2b0345cb9443ad034a754fd049b5a4fc2998b16464f1287bd7a2
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


RAW_DEFAULTS = ["  ('2020-01-01'::date + 1) ", "'a'::text", None]
EXPECTED_PRINTED = ["('2020-01-01'::date + 1)", "'a'::text", None]


def _rows():
    types = ["DATE", "VARCHAR", "INTEGER"]
    columns = []
    for i, (raw, data_type) in enumerate(zip(RAW_DEFAULTS, types), start=1):
        columns.append({
            "table_schema": "core",
            "table_name": "t",
            "column_name": "c" + str(i),
            "ordinal_position": i,
            "data_type": data_type,
            "is_nullable": "YES",
            "column_default": raw,
            "comment": None,
            "is_identity": "NO",
        })
    return {
        "tables": [{"table_schema": "core", "table_name": "t", "comment": None}],
        "columns": columns,
    }


def _find_node(manifest):
    nodes = field(manifest, "nodes")
    matches = [
        n for n in nodes.values()
        if str(field(n, "schema")).lower() == "core"
        and str(field(n, "name")).lower() == "t"
    ]
    assert len(matches) == 1, "expected exactly one node for core.t"
    return matches[0]


def test_ac_dcore_022_default_printed_is_stripped_raw_default():
    dialect = dialect_core.BaseDialect()
    manifest = dialect.build_catalog(_rows())
    node = _find_node(manifest)
    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["c1", "c2", "c3"]

    printed = [field(c, "default_printed") for c in columns]
    assert printed == EXPECTED_PRINTED

    normalizer = dialect_core.BaseDialect()
    for column, raw in zip(columns, RAW_DEFAULTS):
        assert field(column, "default") == normalizer.normalize_default(raw)

    assert field(columns[2], "default") is None