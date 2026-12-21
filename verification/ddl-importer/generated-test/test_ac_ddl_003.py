# hotdocs-criterion: sha256:018ac50768bfe732d83a69981f16e7607753d3877a7e4c10a079f9a59ac0a5b7
"""AC-DDL-003: unnamed constraints get dmt's default names, foreign keys
reference ``table.<relation key>``, and NUMBER(38,0) maps to bigint."""

import ddl_importer


DDL = (
    "CREATE TABLE dw.core.t (id NUMBER(38,0), pid NUMBER(38,0), "
    "PRIMARY KEY (id), FOREIGN KEY (pid) REFERENCES dw.core.p (id), "
    "CHECK (id > 0));"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node_t(result):
    catalog = field(result, "catalog")
    nodes = field(catalog, "nodes")
    assert isinstance(nodes, dict), "catalog nodes must map unique id to node"
    matches = [n for n in nodes.values() if field(n, "name") == "t"]
    assert len(matches) == 1, "expected exactly one node named 't', got %r" % (
        list(nodes.keys()),
    )
    return matches[0]


def test_ac_ddl_003_default_constraint_names_and_fk_ref():
    result = ddl_importer.import_ddl(DDL, "snowflake")
    node = _node_t(result)

    # Primary key gets the default name pk_<t>.
    pk = field(node, "primary_key")
    assert pk is not None, "primary key missing"
    assert field(pk, "name") == "pk_t"
    assert list(field(pk, "columns")) == ["id"]

    # Foreign key gets fk_<t>_<target> and ref_unique_id table.<relation key>.
    fks = list(field(node, "foreign_keys"))
    assert len(fks) == 1, "expected one foreign key, got %r" % (fks,)
    fk = fks[0]
    assert field(fk, "name") == "fk_t_p"
    assert field(fk, "ref_unique_id") == "table.dw.core.p"
    assert list(field(fk, "columns")) == ["pid"]
    assert list(field(fk, "referenced_columns")) == ["id"]

    # Check gets ck_<t>_<n>, numbered from 1.
    checks = list(field(node, "checks"))
    assert len(checks) == 1, "expected one check, got %r" % (checks,)
    assert field(checks[0], "name") == "ck_t_1"

    # NUMBER(38,0) columns import as logical bigint.
    columns = list(field(node, "columns"))
    assert [field(c, "name") for c in columns] == ["id", "pid"]
    for col in columns:
        assert field(col, "type") == "bigint", (
            "column %r has type %r" % (field(col, "name"), field(col, "type"))
        )