# hotdocs-criterion: sha256:7339c5df9155b1218235a025b7ad110838737f90bd9aa6e037133008d910f8fd
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


RAW_DEFAULTS = ["  ('2020-01-01'::date + 1) ", "'a'::text", None]
EXPECTED_PRINTED = ["('2020-01-01'::date + 1)", "'a'::text", None]
DATA_TYPES = ["DATE", "TEXT", "INTEGER"]


def _rows():
    columns = []
    for i, (raw, dtype) in enumerate(zip(RAW_DEFAULTS, DATA_TYPES), start=1):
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


def test_ac_dcore_022_default_printed_is_trimmed_and_not_normalized():
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(_rows())
    node = _find_table(catalog)
    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["c1", "c2", "c3"]

    printed = [field(c, "default_printed") for c in columns]
    assert printed == EXPECTED_PRINTED

    normalizer = dialect_core.BaseDialect()
    expected_defaults = [normalizer.normalize_default(raw) for raw in RAW_DEFAULTS]
    defaults = [field(c, "default") for c in columns]
    assert defaults == expected_defaults
    assert defaults[2] is None