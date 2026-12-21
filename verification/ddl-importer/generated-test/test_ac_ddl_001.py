# hotdocs-criterion: sha256:3d7de92f83a5ab770236988e3c11c33ae771ea0011e514dfa6ff6b0d831f33a2
"""AC-DDL-001: import_ddl turns a postgres CREATE TABLE into a catalog table node."""

import ddl_importer


DDL = (
    "CREATE TABLE core.customer (id BIGSERIAL PRIMARY KEY, "
    "email VARCHAR(320) NOT NULL UNIQUE, status TEXT DEFAULT 'new');"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(node, name):
    for col in field(node, "columns"):
        if field(col, "name") == name:
            return col
    raise AssertionError("column " + repr(name) + " not found")


def test_ac_ddl_001_postgres_create_table_to_catalog_node():
    result = ddl_importer.import_ddl(DDL, "postgres")

    catalog = field(result, "catalog")
    nodes = field(catalog, "nodes")
    assert "table.core.customer" in nodes, sorted(nodes)
    node = nodes["table.core.customer"]

    assert field(node, "unique_id") == "table.core.customer"
    assert field(node, "name") == "customer"
    assert field(node, "schema") == "core"

    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["id", "email", "status"]

    id_col = _column(node, "id")
    assert field(id_col, "type") == "bigint"
    assert field(id_col, "identity") is True
    assert field(id_col, "nullable") is False

    email = _column(node, "email")
    assert field(email, "type") == "string(320)"
    assert field(email, "nullable") is False

    status = _column(node, "status")
    assert field(status, "type") == "string"
    assert field(status, "default") == "'new'"

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_customer"
    assert list(field(pk, "columns")) == ["id"]

    uniques = [
        (field(u, "name"), list(field(u, "columns")))
        for u in field(node, "unique_keys")
    ]
    assert ("uq_customer_email", ["email"]) in uniques, uniques