# hotdocs-criterion: sha256:e7127b24ec7aaa19e450b19bb46e58364b5ae62bc81e50cae28c8dcc6f272c43
"""AC-SNOW-014: the Snowflake checks query reads CHECK_CONSTRAINTS and
build_catalog turns checks rows into a node's checks (covers R-SNOW-005)."""

import dialect_snowflake


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rows():
    return {
        "tables": [
            {"table_schema": "CORE", "table_name": "T", "comment": None},
        ],
        "columns": [
            {
                "table_schema": "CORE",
                "table_name": "T",
                "column_name": "AMOUNT",
                "ordinal_position": 1,
                "data_type": "NUMBER(38,0)",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
        ],
        "checks": [
            {
                "table_schema": "CORE",
                "table_name": "T",
                "constraint_name": "CK_T_AMOUNT",
                "check_clause": "AMOUNT >= 0",
            },
        ],
    }


def test_ac_snow_014_checks_query_and_catalog_checks():
    d = dialect_snowflake.dialect()

    queries = d.introspection_queries(["core"], database="DW")
    assert isinstance(queries, dict)

    # The checks query
    assert "checks" in queries
    checks_sql = queries["checks"]
    assert isinstance(checks_sql, str)
    assert "DW.INFORMATION_SCHEMA.CHECK_CONSTRAINTS" in checks_sql
    assert "CHECK_CLAUSE" in checks_sql
    assert "CONSTRAINT_TABLE" in checks_sql
    lowered = checks_sql.lower()
    assert "'core'" in lowered
    assert ("upper(" in lowered) or ("lower(" in lowered)

    # The indexes query is unchanged: still present, not touched by the
    # checks query, and the same for the same arguments.
    assert "indexes" in queries
    indexes_sql = queries["indexes"]
    assert isinstance(indexes_sql, str)
    assert indexes_sql.strip() != ""
    assert "CHECK_CONSTRAINTS" not in indexes_sql.upper()
    again = dialect_snowflake.dialect().introspection_queries(["core"], database="DW")
    assert again["indexes"] == indexes_sql

    # build_catalog on the rows
    catalog = d.build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.t" in nodes, sorted(nodes)
    node = nodes["table.core.t"]

    checks = field(node, "checks")
    assert len(checks) == 1
    check = checks[0]
    assert field(check, "name") == "CK_T_AMOUNT"
    assert field(check, "expression") == "AMOUNT >= 0"