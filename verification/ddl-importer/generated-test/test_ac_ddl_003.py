# hotdocs-criterion: sha256:4cf0cf1c6a7cacdf87161761f14e821fd497f47cefb3228a200c8dc498d699d6
import ddl_importer


DDL = (
    "CREATE TABLE dw.core.t (id NUMBER(38,0), pid NUMBER(38,0), "
    "PRIMARY KEY (id), FOREIGN KEY (pid) REFERENCES dw.core.p (id), "
    "CHECK (id > 0));"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _find_node(catalog):
    nodes = field(catalog, "nodes")
    values = list(nodes.values()) if isinstance(nodes, dict) else list(nodes)
    matches = [n for n in values if str(field(n, "name")).lower() == "t"]
    assert len(matches) == 1, "expected exactly one node named t, got %d" % len(matches)
    return matches[0]


def test_ac_ddl_003_unnamed_constraints_get_default_names_snowflake():
    result = ddl_importer.import_ddl(DDL, "snowflake")
    catalog = field(result, "catalog")
    node = _find_node(catalog)

    # Primary key default name
    pk = field(node, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_t"
    assert [str(c).lower() for c in field(pk, "columns")] == ["id"]

    # Foreign key default name and ref_unique_id
    fks = list(field(node, "foreign_keys"))
    assert len(fks) == 1
    fk = fks[0]
    assert field(fk, "name") == "fk_t_p"
    assert field(fk, "ref_unique_id") == "table.dw.core.p"
    assert [str(c).lower() for c in field(fk, "columns")] == ["pid"]
    assert [str(c).lower() for c in field(fk, "referenced_columns")] == ["id"]

    # Check default name
    checks = list(field(node, "checks"))
    assert len(checks) == 1
    assert field(checks[0], "name") == "ck_t_1"

    # Column type NUMBER(38,0) -> bigint
    columns = list(field(node, "columns"))
    by_name = {str(field(c, "name")).lower(): c for c in columns}
    assert "id" in by_name
    assert field(by_name["id"], "type") == "bigint"
    assert "pid" in by_name
    assert field(by_name["pid"], "type") == "bigint"