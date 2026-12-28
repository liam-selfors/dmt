# hotdocs-criterion: sha256:38df2ccb0c1ffa7b3e45575e82c7d99813e600c53cb0529c65b46647bdbf252e
import copy
import dataclasses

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
                "data_type": "VARCHAR(100)",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
        ],
        "key_constraints": [],
        "foreign_keys": [],
        "checks": [],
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


def full_rows():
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
    return rows


def find_node(catalog, name):
    nodes = field(catalog, "nodes")
    matches = [n for n in nodes.values() if field(n, "name") == name]
    assert len(matches) == 1, matches
    return matches[0]


def find_index(node, name):
    matches = [i for i in field(node, "indexes") if field(i, "name") == name]
    assert len(matches) == 1, matches
    return matches[0]


def test_ac_dcore_026_index_postgres_and_platform():
    catalog = dialect_core.BaseDialect().build_catalog(copy.deepcopy(full_rows()))
    node = find_node(catalog, "t")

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
                {"name": "gin_trgm_ops", "schema": "ext", "method": "gin", "is_visible": False}
            ],
            "schemas": ["core", "ext", "Empty One"],
        }
    }


def test_ac_dcore_026_only_schemas_rows():
    rows = base_rows()
    rows["schemas"] = [{"schema_name": "core"}]
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    assert field(catalog, "platform") == {
        "postgres": {"extensions": [], "opclasses": [], "schemas": ["core"]}
    }


def test_ac_dcore_026_no_platform_rows_gives_none():
    catalog = dialect_core.BaseDialect().build_catalog(base_rows())
    assert field(catalog, "platform") is None


def test_ac_dcore_026_base_create_index_ignores_postgres():
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(copy.deepcopy(full_rows()))
    node = find_node(catalog, "t")
    ix_g = find_index(node, "ix_g")
    assert field(ix_g, "postgres") is not None

    statements = dialect.create_index(node, ix_g)
    assert statements == ["CREATE INDEX ix_g ON core.t (label)"]
    for sql in statements:
        assert "gin" not in sql.lower()
        assert "using" not in sql.lower()

    if dataclasses.is_dataclass(ix_g):
        plain = dataclasses.replace(ix_g, postgres=None)
        assert dialect.create_index(node, plain) == statements