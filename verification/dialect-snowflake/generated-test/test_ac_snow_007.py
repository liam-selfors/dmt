# hotdocs-criterion: sha256:821dc3f6486808c46315baa1766e7b289c1b7c71ddd4e0001fdc2454d9b9e48e
import dialect_snowflake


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
                "data_type": "NUMBER(38,0)",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "YES",
            },
            {
                "table_schema": "CORE",
                "table_name": "ORDERS",
                "column_name": "CUSTOMER_ID",
                "ordinal_position": 2,
                "data_type": "NUMBER(38,0)",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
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
        "foreign_keys": [
            {
                "table_schema": "CORE",
                "table_name": "ORDERS",
                "constraint_name": "FK_ORDERS_CUSTOMER",
                "column_name": "CUSTOMER_ID",
                "ordinal_position": 1,
                "ref_schema": "CORE",
                "ref_table": "CUSTOMER",
                "ref_column": "ID",
                "on_delete": "NO ACTION",
                "on_update": None,
            },
        ],
    }


def _find_node(nodes, unique_id):
    matches = [v for k, v in nodes.items() if str(k).lower() == unique_id.lower()]
    assert len(matches) == 1, "expected one node " + repr(unique_id) + ", got keys " + repr(list(nodes.keys()))
    return matches[0]


def _find_column(columns, name):
    matches = [c for c in columns if str(field(c, "name")).lower() == name.lower()]
    assert len(matches) == 1, "expected one column " + repr(name)
    return matches[0]


def test_build_catalog_accepts_upper_case_snowflake_rows():
    d = dialect_snowflake.dialect()
    catalog = d.build_catalog(_rows())
    nodes = field(catalog, "nodes")

    node = _find_node(nodes, "table.core.orders")

    assert field(node, "description") == "Orders"

    columns = field(node, "columns")
    names = [str(field(c, "name")).lower() for c in columns]
    assert names == ["id", "customer_id"]

    id_col = _find_column(columns, "ID")
    assert field(id_col, "type") == "bigint"
    assert field(id_col, "nullable") is False
    assert field(id_col, "identity") is True

    cust_col = _find_column(columns, "CUSTOMER_ID")
    assert field(cust_col, "nullable") is True
    assert field(cust_col, "identity") is False

    pk = field(node, "primary_key")
    assert pk is not None
    assert str(field(pk, "name")).lower() == "pk_orders"
    assert [str(c).lower() for c in field(pk, "columns")] == ["id"]

    fks = field(node, "foreign_keys")
    assert len(fks) == 1
    fk = fks[0]
    assert str(field(fk, "name")).lower() == "fk_orders_customer"
    assert [str(c).lower() for c in field(fk, "columns")] == ["customer_id"]
    assert str(field(fk, "ref_unique_id")).lower() == "table.core.customer"
    assert [str(c).lower() for c in field(fk, "referenced_columns")] == ["id"]
    assert field(fk, "on_delete") == "no_action"