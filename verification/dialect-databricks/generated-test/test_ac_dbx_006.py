# hotdocs-criterion: sha256:b98d7f30b437dbd283c33967742e82f2078e0b94572ed36e61c7af238f1fb035
import pytest

import dialect_databricks


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _rows():
    return {
        "tables": [
            {"table_schema": "core", "table_name": "orders", "comment": "Orders"},
        ],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "bigint",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "YES",
            },
        ],
        "key_constraints": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "pk_orders",
                "constraint_type": "PRIMARY KEY",
                "column_name": "id",
                "ordinal_position": 1,
            },
        ],
        "checks": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "ck_orders_1",
                "check_clause": "amount >= 0",
            },
        ],
    }


def _norm(sql):
    return sql.lower().replace("`", "").replace('"', "")


def test_ac_dbx_006_introspection_queries_and_build_catalog():
    d = dialect_databricks.dialect()

    queries = d.introspection_queries(["core"], database="main")
    assert isinstance(queries, dict)
    for name in ("tables", "columns", "key_constraints", "foreign_keys", "checks", "indexes"):
        assert name in queries

    all_sql = _norm(" ".join(str(v) for v in queries.values()))
    assert "main.information_schema.check_constraints" in all_sql
    assert "main.information_schema.check_constraints" in _norm(str(queries["checks"]))
    assert "full_data_type" in _norm(str(queries["columns"]))

    catalog = d.build_catalog(_rows())
    nodes = field(catalog, "nodes")
    assert "table.core.orders" in nodes
    node = nodes["table.core.orders"]

    assert field(node, "description") == "Orders"

    columns = field(node, "columns")
    assert len(columns) == 1
    col = columns[0]
    assert field(col, "name") == "id"
    assert field(col, "type") == "bigint"
    assert field(col, "identity") is True

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_orders"
    assert list(field(pk, "columns")) == ["id"]

    checks = field(node, "checks")
    assert len(checks) == 1
    assert field(checks[0], "name") == "ck_orders_1"
    assert field(checks[0], "expression") == "amount >= 0"


def test_ac_dbx_006_database_none_raises():
    d = dialect_databricks.dialect()
    with pytest.raises(ValueError):
        d.introspection_queries(["core"], database=None)