# hotdocs-criterion: sha256:f28545621c5b826d81949f382082a100c166692991681a620cab987f072ee36f
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def base_rows():
    return {
        "tables": [
            {"table_schema": "core", "table_name": "t", "comment": None},
        ],
        "columns": [
            {"table_schema": "core", "table_name": "t", "column_name": "id",
             "ordinal_position": 1, "data_type": "INTEGER", "is_nullable": "NO",
             "column_default": None, "comment": None, "is_identity": "NO"},
            {"table_schema": "core", "table_name": "t", "column_name": "label",
             "ordinal_position": 2, "data_type": "VARCHAR", "is_nullable": "YES",
             "column_default": None, "comment": None, "is_identity": "NO"},
        ],
        "key_constraints": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [
            {"table_schema": "core", "table_name": "t", "index_name": "ix_g",
             "is_unique": False, "column_name": "label", "ordinal_position": 1,
             "method": "gin", "opclass": "gin_trgm_ops"},
            {"table_schema": "core", "table_name": "t", "index_name": "ix_b",
             "is_unique": False, "column_name": "id", "ordinal_position": 1,
             "method": "btree", "opclass": None},
            {"table_schema": "core", "table_name": "t", "index_name": "ix_n",
             "is_unique": False, "column_name": "id", "ordinal_position": 1},
        ],
    }


def find_table(catalog):
    nodes = field(catalog, "nodes")
    matches = [n for n in nodes.values() if field(n, "name") == "t"]
    assert len(matches) == 1
    return matches[0]


def indexes_by_name(node):
    return {field(i, "name"): i for i in field(node, "indexes")}


def test_ac_dcore_026():
    rows = base_rows()
    rows["extensions"] = [{"name": "pg_trgm", "schema": "ext"}]
    rows["opclasses"] = [{"name": "gin_trgm_ops", "schema": "ext",
                          "method": "gin", "is_visible": False}]
    rows["schemas"] = [{"schema_name": "core"}, {"schema_name": "ext"},
                       {"schema_name": "Empty One"}]

    catalog = dialect_core.BaseDialect().build_catalog(rows)
    node = find_table(catalog)
    idx = indexes_by_name(node)
    assert set(idx) == {"ix_g", "ix_b", "ix_n"}
    assert field(idx["ix_g"], "postgres") == {"method": "gin", "opclass": ["gin_trgm_ops"]}
    assert field(idx["ix_b"], "postgres") is None
    assert field(idx["ix_n"], "postgres") is None

    assert field(catalog, "platform") == {
        "postgres": {
            "extensions": [{"name": "pg_trgm", "schema": "ext"}],
            "opclasses": [{"name": "gin_trgm_ops", "schema": "ext",
                           "method": "gin", "is_visible": False}],
            "schemas": ["core", "ext", "Empty One"],
        }
    }

    # Only schemas rows
    rows2 = base_rows()
    rows2["schemas"] = [{"schema_name": "core"}]
    catalog2 = dialect_core.BaseDialect().build_catalog(rows2)
    assert field(catalog2, "platform") == {
        "postgres": {"extensions": [], "opclasses": [], "schemas": ["core"]}
    }

    # No extensions, opclasses or schemas
    rows3 = base_rows()
    catalog3 = dialect_core.BaseDialect().build_catalog(rows3)
    assert field(catalog3, "platform") is None

    # Base create_index ignores postgres
    dialect = dialect_core.BaseDialect()
    dialect.bind(catalog)
    sql = dialect.create_index(node, idx["ix_g"])
    assert list(sql) == ["CREATE INDEX ix_g ON core.t (label)"]