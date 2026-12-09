# hotdocs-criterion: sha256:7c55d217ad8a7bdea513e86033bf26e827028eb30201b1551b6b1c6c6ae9362d
"""AC-SNOW-007: build_catalog accepts upper-case Snowflake rows with YES/NO flags."""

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


def _find_node(catalog):
    nodes = field(catalog, "nodes")
    matches = [v for k, v in nodes.items() if k.lower() == "table.core.orders"]
    assert len(matches) == 1, "expected node table.core.orders, got " + repr(list(nodes))
    return matches[0]


def test_ac_snow_007_upper_case_rows_build_catalog():
    d = dialect_snowflake.dialect()
    catalog = d.build_catalog(_rows())
    node = _find_node(catalog)

    assert field(node, "description") == "Orders"

    columns = field(node, "columns")
    names = [field(c, "name") for c in columns]
    assert names == ["ID", "CUSTOMER_ID"]

    id_col = columns[0]
    assert field(id_col, "type") == "bigint"
    assert field(id_col, "nullable") is False
    assert field(id_col, "identity") is True

    cust_col = columns[1]
    assert field(cust_col, "nullable") is True
    assert field(cust_col, "identity") is False

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name").lower() == "pk_orders"
    assert field(pk, "columns") == ["ID"]

    fks = field(node, "foreign_keys")
    assert len(fks) == 1
    fk = fks[0]
    assert field(fk, "name").lower() == "fk_orders_customer"
    assert field(fk, "columns") == ["CUSTOMER_ID"]
    assert field(fk, "ref_unique_id").lower() == "table.core.customer"
    assert field(fk, "referenced_columns") == ["ID"]
    assert field(fk, "on_delete") == "no_action"