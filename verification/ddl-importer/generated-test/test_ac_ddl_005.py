# hotdocs-criterion: sha256:ab607c95ced6f690e488fab76d4273994259576e481556a01e2cbc85ad137d3d
import ddl_importer


DDL = (
    "CREATE TABLE s.t (id INT, a INT, b INT, UNIQUE (a, b), CHECK (a > 0), CHECK (b > 0)); "
    "ALTER TABLE s.t ADD PRIMARY KEY (id); "
    "CREATE UNIQUE INDEX ix_t_b ON s.t (b); "
    "COMMENT ON COLUMN s.t.a IS 'First';"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _columns_by_name(node):
    return {field(c, "name"): c for c in field(node, "columns")}


def test_ac_ddl_005_unnamed_constraints_get_default_names():
    result = ddl_importer.import_ddl(DDL, "postgres")

    warnings = field(result, "warnings")
    assert list(warnings) == []

    catalog = field(result, "catalog")
    nodes = field(catalog, "nodes")
    assert "table.s.t" in nodes, sorted(nodes)
    node = nodes["table.s.t"]

    # Primary key
    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_t"
    assert list(field(pk, "columns")) == ["id"]

    cols = _columns_by_name(node)
    assert set(["id", "a", "b"]).issubset(set(cols))
    assert field(cols["id"], "nullable") is False

    # Unique key
    uks = field(node, "unique_keys")
    uk_by_name = {field(u, "name"): u for u in uks}
    assert "uq_t_a_b" in uk_by_name, sorted(uk_by_name)
    assert list(field(uk_by_name["uq_t_a_b"], "columns")) == ["a", "b"]

    # Checks, in order
    checks = field(node, "checks")
    check_names = [field(c, "name") for c in checks]
    assert check_names == ["ck_t_1", "ck_t_2"]

    # Unique index
    indexes = field(node, "indexes")
    ix_by_name = {field(i, "name"): i for i in indexes}
    assert "ix_t_b" in ix_by_name, sorted(ix_by_name)
    ix = ix_by_name["ix_t_b"]
    assert list(field(ix, "columns")) == ["b"]
    assert field(ix, "unique") is True

    # Descriptions
    assert field(cols["a"], "description") == "First"
    assert field(cols["id"], "description") == ""
    assert field(cols["b"], "description") == ""