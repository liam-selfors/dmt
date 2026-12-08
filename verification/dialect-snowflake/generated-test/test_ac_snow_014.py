# hotdocs-criterion: sha256:c8600c492a77681bc401e7e6c5489261ac28cbe6d435efb116ffff0bb5ea12cf
import dialect_snowflake


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _queries():
    d = dialect_snowflake.dialect()
    return d, d.introspection_queries(["core"], database="DW")


def test_checks_query_reads_check_constraints_with_case_insensitive_schema_filter():
    _, queries = _queries()
    assert "checks" in queries
    sql = queries["checks"]
    assert isinstance(sql, str)
    assert "DW.INFORMATION_SCHEMA.CHECK_CONSTRAINTS" in sql
    assert "CHECK_CLAUSE" in sql
    assert "CONSTRAINT_TABLE" in sql
    lowered = sql.lower()
    assert "'core'" in lowered
    assert ("upper(" in lowered) or ("lower(" in lowered)


def test_indexes_query_unchanged():
    _, queries = _queries()
    assert "indexes" in queries
    sql = queries["indexes"]
    assert isinstance(sql, str)
    assert sql.strip() != ""
    assert "CHECK_CONSTRAINTS" not in sql.upper()
    assert sql != queries["checks"]
    # Calling again yields the same indexes query text.
    _, again = _queries()
    assert again["indexes"] == sql


def test_build_catalog_attaches_check_to_table_node():
    d, _ = _queries()
    rows = {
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
    catalog = d.build_catalog(rows)
    nodes = field(catalog, "nodes")
    assert "table.core.t" in nodes, list(nodes)
    node = nodes["table.core.t"]
    checks = field(node, "checks")
    assert len(checks) == 1
    check = checks[0]
    assert field(check, "name") == "CK_T_AMOUNT"
    assert field(check, "expression") == "AMOUNT >= 0"