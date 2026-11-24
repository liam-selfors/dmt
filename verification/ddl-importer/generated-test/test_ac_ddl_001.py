# hotdocs-criterion: sha256:fb22c98edaf4bce7591993926984e5ca7f85655bdcb0edacdb98d78fc634fac0
import ddl_importer


DDL = (
    "CREATE TABLE core.customer ("
    "id BIGSERIAL PRIMARY KEY, "
    "email VARCHAR(320) NOT NULL UNIQUE, "
    "status TEXT DEFAULT 'new');"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(columns, name):
    for c in columns:
        if field(c, "name") == name:
            return c
    raise AssertionError("column " + repr(name) + " not found")


def test_ac_ddl_001_postgres_create_table_imported():
    result = ddl_importer.import_ddl(DDL, "postgres")

    catalog = field(result, "catalog")
    warnings = field(result, "warnings")
    assert isinstance(warnings, list)

    nodes = field(catalog, "nodes")
    assert "table.core.customer" in nodes, list(nodes)
    node = nodes["table.core.customer"]

    assert field(node, "unique_id") == "table.core.customer"
    assert field(node, "resource_type") == "table"
    assert field(node, "name") == "customer"
    assert field(node, "schema") == "core"

    columns = field(node, "columns")
    assert [field(c, "name") for c in columns] == ["id", "email", "status"]

    id_col = _column(columns, "id")
    assert field(id_col, "type") == "bigint"
    assert field(id_col, "identity") is True
    assert field(id_col, "nullable") is False

    email_col = _column(columns, "email")
    assert field(email_col, "type") == "string(320)"
    assert field(email_col, "nullable") is False

    status_col = _column(columns, "status")
    assert field(status_col, "type") == "string"
    assert field(status_col, "default") == "'new'"

    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_customer"
    assert list(field(pk, "columns")) == ["id"]

    uks = field(node, "unique_keys")
    matching = [uk for uk in uks if field(uk, "name") == "uq_customer_email"]
    assert len(matching) == 1, [field(uk, "name") for uk in uks]
    assert list(field(matching[0], "columns")) == ["email"]