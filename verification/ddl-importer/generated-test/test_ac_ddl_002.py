# hotdocs-criterion: sha256:6e8b812e13ff35c6be436ec40ae811077e1b78978d40c09cd9ff699b5f90cccd
"""AC-DDL-002: ALTER TABLE / CREATE INDEX / COMMENT ON are applied to tables
created earlier in the text; statements naming an unknown table warn."""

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
    "ALTER TABLE orders ADD CONSTRAINT fk1 FOREIGN KEY (customer_id) "
    "REFERENCES customer (id) ON DELETE CASCADE;\n"
    "CREATE INDEX ix_o ON orders (customer_id);\n"
    "COMMENT ON TABLE orders IS 'Orders';\n"
    "ALTER TABLE ghost ADD PRIMARY KEY (id);\n"
)


def _find_node(nodes, name):
    if isinstance(nodes, dict):
        values = list(nodes.values())
    else:
        values = list(nodes)
    matches = [n for n in values if field(n, "name") == name]
    assert len(matches) == 1, "expected exactly one node named " + repr(name)
    return matches[0]


def test_ac_ddl_002_alter_index_comment_applied_and_unknown_table_warns():
    result = ddl_importer.import_ddl(DDL, "postgres", default_schema="public")

    catalog = field(result, "catalog")
    warnings = field(result, "warnings")
    nodes = field(catalog, "nodes")

    orders = _find_node(nodes, "orders")

    # Foreign key fk1 -> table.public.customer with on_delete cascade
    fks = field(orders, "foreign_keys")
    fk_matches = [fk for fk in fks if field(fk, "name") == "fk1"]
    assert len(fk_matches) == 1, "orders should have foreign key fk1"
    fk = fk_matches[0]
    assert field(fk, "ref_unique_id") == "table.public.customer"
    assert field(fk, "on_delete") == "cascade"
    assert list(field(fk, "columns")) == ["customer_id"]
    assert list(field(fk, "referenced_columns")) == ["id"]

    # Index ix_o
    indexes = field(orders, "indexes")
    ix_matches = [ix for ix in indexes if field(ix, "name") == "ix_o"]
    assert len(ix_matches) == 1, "orders should have index ix_o"
    assert list(field(ix_matches[0], "columns")) == ["customer_id"]

    # Description from COMMENT ON TABLE
    assert field(orders, "description") == "Orders"

    # Unknown table ghost warns
    assert any("unknown table ghost" in w for w in warnings), (
        "warnings should mention 'unknown table ghost', got " + repr(warnings)
    )

    # ghost was not created
    for n in (nodes.values() if isinstance(nodes, dict) else nodes):
        assert field(n, "name") != "ghost"