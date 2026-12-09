# hotdocs-criterion: sha256:ddb6839e0a7e5407901d3c5a464259b2d1772f878e47238c58bbc2b6e88c9942
import re

import dialect_oracle


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


OWNER_RE = re.compile(
    r"UPPER\(\s*(\w+\.)?(owner|table_owner)\s*\)\s+IN\s+\('CORE'\)",
    re.IGNORECASE,
)

QUERY_NAMES = ["tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"]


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
    for col in field(node, "columns"):
        if str(field(col, "name")).upper() == name.upper():
            return col
    raise AssertionError("column " + repr(name) + " not found")


def test_ac_ora_006_introspection_queries_and_build_catalog():
    d = dialect_oracle.dialect()

    queries = d.introspection_queries(["core"])
    assert isinstance(queries, dict)
    for name in QUERY_NAMES:
        assert name in queries, "missing query " + repr(name)

    all_sql = "\n".join(str(queries[n]) for n in QUERY_NAMES)
    upper_sql = all_sql.upper()
    assert "ALL_TAB_COLUMNS" in upper_sql
    assert "ALL_CONS_COLUMNS" in upper_sql
    assert "SEARCH_CONDITION_VC" in upper_sql

    for name in QUERY_NAMES:
        sql = str(queries[name])
        assert OWNER_RE.search(sql), (
            "query " + repr(name) + " lacks an UPPER(owner) IN ('CORE') filter: " + sql
        )

    catalog = d.build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes, "nodes: " + repr(list(nodes))
    node = nodes["table.core.orders"]

    cols = field(node, "columns")
    assert [str(field(c, "name")).upper() for c in cols] == ["ID", "NOTE"]

    id_col = _column(node, "ID")
    assert field(id_col, "type") == "bigint"
    assert field(id_col, "identity") is True

    note_col = _column(node, "NOTE")
    assert field(note_col, "type") == "string(20)"
    assert field(note_col, "default") == "'x'"
    assert field(note_col, "description") == "a note"

    pk = field(node, "primary_key")
    assert pk is not None
    assert str(field(pk, "name")).upper() == "PK_ORDERS"
    assert [str(c).upper() for c in field(pk, "columns")] == ["ID"]

    checks = field(node, "checks")
    assert [str(field(c, "name")).upper() for c in checks] == ["CK_ORDERS_1"]
    assert field(checks[0], "expression") == "amount >= 0"