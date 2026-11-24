# hotdocs-criterion: sha256:1042532deb3892241f1070e79c1b1d787e410363d2c5480e80cf9e969115814f
import ddl_importer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


DDL = (
    "CREATE TABLE customer (\n"
    "    id integer,\n"
    "    name varchar(100)\n"
    ");\n"
    "CREATE TABLE orders (\n"
    "    id integer,\n"
    "    customer_id integer,\n"
    "    amount numeric(10, 2)\n"
    ");\n"
    "ALTER TABLE orders ADD CONSTRAINT fk1 FOREIGN KEY (customer_id) REFERENCES customer (id) ON DELETE CASCADE;\n"
    "CREATE INDEX ix_o ON orders (customer_id);\n"
    "COMMENT ON TABLE orders IS 'Orders';\n"
    "ALTER TABLE ghost ADD PRIMARY KEY (id);\n"
)


def _find_node(catalog, name):
    nodes = field(catalog, "nodes")
    values = list(nodes.values()) if isinstance(nodes, dict) else list(nodes)
    matches = [n for n in values if field(n, "name") == name]
    assert len(matches) == 1, "expected exactly one node named " + repr(name)
    return matches[0]


def test_alter_index_comment_applied_and_unknown_table_warned():
    result = ddl_importer.import_ddl(DDL, "postgres", default_schema="public")
    catalog = field(result, "catalog")
    warnings = field(result, "warnings")

    orders = _find_node(catalog, "orders")

    fks = field(orders, "foreign_keys")
    fk_matches = [fk for fk in fks if field(fk, "name") == "fk1"]
    assert len(fk_matches) == 1, fks
    fk = fk_matches[0]
    assert field(fk, "ref_unique_id") == "table.public.customer"
    assert field(fk, "on_delete") == "cascade"
    assert list(field(fk, "columns")) == ["customer_id"]
    assert list(field(fk, "referenced_columns")) == ["id"]

    indexes = field(orders, "indexes")
    ix_matches = [ix for ix in indexes if field(ix, "name") == "ix_o"]
    assert len(ix_matches) == 1, indexes
    assert list(field(ix_matches[0], "columns")) == ["customer_id"]

    assert field(orders, "description") == "Orders"

    assert any("unknown table ghost" in w for w in warnings), warnings

    names = [
        field(n, "name")
        for n in (
            field(catalog, "nodes").values()
            if isinstance(field(catalog, "nodes"), dict)
            else field(catalog, "nodes")
        )
    ]
    assert "ghost" not in names