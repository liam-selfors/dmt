# hotdocs-criterion: sha256:acfc889a565631fd0871a155273f018950f197a87065059fa9d3351fb2f7bd89
"""AC-DDL-005: unnamed constraints get dmt's default names on postgres import."""

import ddl_importer


DDL = (
    "CREATE TABLE s.t (id INT, a INT, b INT, UNIQUE (a, b), CHECK (a > 0), CHECK (b > 0)); "
    "ALTER TABLE s.t ADD PRIMARY KEY (id); "
    "CREATE UNIQUE INDEX ix_t_b ON s.t (b); "
    "COMMENT ON COLUMN s.t.a IS 'First';"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(node, name):
    for col in field(node, "columns"):
        if field(col, "name") == name:
            return col
    raise AssertionError("column " + repr(name) + " not found")


def test_ac_ddl_005_default_constraint_names():
    result = ddl_importer.import_ddl(DDL, "postgres")

    warnings = field(result, "warnings")
    assert list(warnings) == []

    catalog = field(result, "catalog")
    nodes = field(catalog, "nodes")
    assert "table.s.t" in nodes, "nodes present: " + repr(list(nodes))
    node = nodes["table.s.t"]

    # Primary key pk_t [id]
    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_t"
    assert list(field(pk, "columns")) == ["id"]

    # id is not nullable
    assert field(_column(node, "id"), "nullable") is False

    # Unique key uq_t_a_b [a, b]
    uks = list(field(node, "unique_keys"))
    assert [field(u, "name") for u in uks] == ["uq_t_a_b"]
    assert list(field(uks[0], "columns")) == ["a", "b"]

    # Checks ck_t_1 and ck_t_2 in that order
    checks = list(field(node, "checks"))
    assert [field(c, "name") for c in checks] == ["ck_t_1", "ck_t_2"]

    # Unique index ix_t_b [b]
    indexes = list(field(node, "indexes"))
    matching = [ix for ix in indexes if field(ix, "name") == "ix_t_b"]
    assert len(matching) == 1, "indexes: " + repr(indexes)
    ix = matching[0]
    assert list(field(ix, "columns")) == ["b"]
    assert field(ix, "unique") is True

    # Column descriptions
    assert field(_column(node, "a"), "description") == "First"
    assert field(_column(node, "id"), "description") == ""
    assert field(_column(node, "b"), "description") == ""