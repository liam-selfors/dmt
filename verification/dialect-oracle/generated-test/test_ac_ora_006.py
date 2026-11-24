# hotdocs-criterion: sha256:e1911abdfd8d59a48477e20210a586f65d95845a1bc9b6ca5c26cab167d95a5a
import re

import dialect_oracle


QUERY_NAMES = {"tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"}

OWNER_RE = re.compile(
    r"UPPER\(\s*(\w+\.)?(owner|table_owner)\s*\)\s+IN\s+\('CORE'\)",
    re.IGNORECASE,
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rows():
    return {
        "tables": [
            {"table_schema": "CORE", "table_name": "ORDERS", "comment": "Orders"},
        ],
        "columns": [
            {
                "table_schema": "CORE",
                "table_name": "ORDERS",
                "column_name": "ID",
                "ordinal_position": 1,
                "data_type": "NUMBER(19)",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "YES",
            },
            {
                "table_schema": "CORE",
                "table_name": "ORDERS",
                "column_name": "NOTE",
                "ordinal_position": 2,
                "data_type": "VARCHAR2(20 CHAR)",
                "is_nullable": "YES",
                "column_default": "'x' \n",
                "comment": "a note",
                "is_identity": "NO",
            },
        ],
        "key_constraints": [
            {
                "table_schema": "CORE",
                "table_name": "ORDERS",
                "constraint_name": "PK_ORDERS",
                "constraint_type": "PRIMARY KEY",
                "column_name": "ID",
                "ordinal_position": 1,
            },
        ],
        "checks": [
            {
                "table_schema": "CORE",
                "table_name": "ORDERS",
                "constraint_name": "CK_ORDERS_1",
                "check_clause": "amount >= 0",
            },
        ],
    }


def _column(node, name):
    for c in field(node, "columns"):
        if str(field(c, "name")).upper() == name.upper():
            return c
    raise AssertionError("column " + name + " not found")


def test_ac_ora_006_introspection_queries_and_build_catalog():
    d = dialect_oracle.dialect()

    queries = d.introspection_queries(["core"])
    assert set(queries.keys()) == QUERY_NAMES
    assert len(queries) == 6

    joined = "\n".join(queries[k] for k in sorted(queries)).upper()
    assert "ALL_TAB_COLUMNS" in joined
    assert "ALL_CONS_COLUMNS" in joined
    assert "SEARCH_CONDITION_VC" in joined

    for name in sorted(queries):
        sql = queries[name]
        assert OWNER_RE.search(sql), "query " + name + " lacks owner filter: " + sql

    catalog = d.build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    node = nodes["table.core.orders"]

    cols = field(node, "columns")
    assert [str(field(c, "name")).upper() for c in cols] == ["ID", "NOTE"]

    id_col = _column(node, "ID")
    assert field(id_col, "type") == "bigint"
    assert field(id_col, "identity") is True

    note = _column(node, "NOTE")
    assert field(note, "type") == "string(20)"
    assert field(note, "default") == "'x'"
    assert field(note, "description") == "a note"

    pk = field(node, "primary_key")
    assert pk is not None
    assert str(field(pk, "name")).upper() == "PK_ORDERS"
    assert [str(c).upper() for c in field(pk, "columns")] == ["ID"]

    checks = field(node, "checks")
    assert [str(field(c, "name")).upper() for c in checks] == ["CK_ORDERS_1"]