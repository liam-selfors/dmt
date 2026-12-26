# hotdocs-criterion: sha256:98af30e4e1fd6a2b5148992f1c868d1339a9eb065322b280f23b2f173b3f233f
import copy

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
    return rows


def find_table(catalog):
    nodes = field(catalog, "nodes")
    matches = [n for n in nodes.values() if field(n, "name") == "t"]
    assert len(matches) == 1, list(nodes)
    return matches[0]


def index_by_name(node):
    return {field(i, "name"): i for i in field(node, "indexes")}


def test_index_postgres_and_catalog_platform():
    catalog = dialect_core.BaseDialect().build_catalog(full_rows())
    node = find_table(catalog)
    indexes = index_by_name(node)
    assert set(indexes) == {"ix_g", "ix_b", "ix_n"}

    pg = field(indexes["ix_g"], "postgres")
    assert pg is not None
    assert dict(pg) == {"method": "gin", "opclass": ["gin_trgm_ops"]}
    assert list(field(pg, "opclass")) == ["gin_trgm_ops"]

    assert field(indexes["ix_b"], "postgres") is None
    assert field(indexes["ix_n"], "postgres") is None

    platform = field(catalog, "platform")
    assert platform == {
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
        }
    }


def test_platform_none_without_extensions_or_opclasses():
    catalog = dialect_core.BaseDialect().build_catalog(copy.deepcopy(base_rows()))
    assert field(catalog, "platform") is None
    node = find_table(catalog)
    indexes = index_by_name(node)
    pg = field(indexes["ix_g"], "postgres")
    assert dict(pg) == {"method": "gin", "opclass": ["gin_trgm_ops"]}


def test_base_create_index_ignores_postgres():
    dialect = dialect_core.BaseDialect()
    catalog = dialect.build_catalog(full_rows())
    node = find_table(catalog)
    ix_g = index_by_name(node)["ix_g"]
    assert field(ix_g, "postgres") is not None
    statements = dialect.bind(catalog).create_index(node, ix_g)
    assert list(statements) == ["CREATE INDEX ix_g ON core.t (label)"]