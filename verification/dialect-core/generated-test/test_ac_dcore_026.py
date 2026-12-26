# hotdocs-criterion: sha256:36a8f1354bc3b9ff158f17c8d4d3c307ffa844f0f533703383ad6f91df601fdf
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def base_rows():
    return {
        "tables": [
            {"table_schema": "core", "table_name": "t", "comment": None},
        ],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "t",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "INTEGER",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
            {
                "table_schema": "core",
                "table_name": "t",
                "column_name": "label",
                "ordinal_position": 2,
                "data_type": "VARCHAR",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
        ],
        "indexes": [
            {
                "table_schema": "core",
                "table_name": "t",
                "index_name": "ix_g",
                "is_unique": False,
                "column_name": "label",
                "ordinal_position": 1,
                "method": "gin",
                "opclass": "gin_trgm_ops",
            },
            {
                "table_schema": "core",
                "table_name": "t",
                "index_name": "ix_b",
                "is_unique": False,
                "column_name": "id",
                "ordinal_position": 1,
                "method": "btree",
                "opclass": None,
            },
            {
                "table_schema": "core",
                "table_name": "t",
                "index_name": "ix_n",
                "is_unique": False,
                "column_name": "id",
                "ordinal_position": 1,
            },
        ],
    }


def find_table(catalog, name):
    nodes = field(catalog, "nodes")
    matches = [n for n in nodes.values() if field(n, "name") == name]
    assert len(matches) == 1, matches
    return matches[0]


def find_index(node, name):
    matches = [i for i in field(node, "indexes") if field(i, "name") == name]
    assert len(matches) == 1, matches
    return matches[0]


def test_ac_dcore_026_postgres_index_and_platform():
    rows = base_rows()
    rows["extensions"] = [{"name": "pg_trgm", "schema": "ext"}]
    rows["opclasses"] = [
        {"name": "gin_trgm_ops", "schema": "ext", "method": "gin", "is_visible": False}
    ]
    rows["schemas"] = [
        {"schema_name": "core"},
        {"schema_name": "ext"},
        {"schema_name": "Empty One"},
    ]

    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(rows)

    node = find_table(catalog, "t")
    ix_g = find_index(node, "ix_g")
    ix_b = find_index(node, "ix_b")
    ix_n = find_index(node, "ix_n")

    assert field(ix_g, "postgres") == {"method": "gin", "opclass": ["gin_trgm_ops"]}
    assert field(ix_b, "postgres") is None
    assert field(ix_n, "postgres") is None

    assert field(catalog, "platform") == {
        "postgres": {
            "extensions": [{"name": "pg_trgm", "schema": "ext"}],
            "opclasses": [
                {
                    "name": "gin_trgm_ops",
                    "schema": "ext",
                    "method": "gin",
                    "is_visible": False,
                }
            ],
            "schemas": ["core", "ext", "Empty One"],
        }
    }

    # The base create_index ignores postgres.
    rel = dialect.relation(node)
    assert rel == "core.t"
    assert dialect.create_index(node, ix_g) == ["CREATE INDEX ix_g ON core.t (label)"]


def test_ac_dcore_026_only_schemas_rows():
    rows = base_rows()
    rows["schemas"] = [{"schema_name": "core"}]
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    assert field(catalog, "platform") == {
        "postgres": {"extensions": [], "opclasses": [], "schemas": ["core"]}
    }


def test_ac_dcore_026_no_platform_rows_gives_none():
    rows = base_rows()
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    assert field(catalog, "platform") is None