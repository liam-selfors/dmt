# hotdocs-criterion: sha256:bb8216368ad9dc7a2297043bdb26e4cf472ff95be3c2125bf1a88587dc8f6c68
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _table_row(schema, name):
    return {"table_schema": schema, "table_name": name, "comment": None}


def _column_row(schema, table, name, position):
    return {
        "table_schema": schema,
        "table_name": table,
        "column_name": name,
        "ordinal_position": position,
        "data_type": "INTEGER",
        "is_nullable": "YES",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }


def _base_rows():
    tables = [
        _table_row("main", "t"),
        _table_row("main", "p"),
        _table_row("main", "q"),
    ]
    columns = []
    for i, name in enumerate(["a_b", "c", "a", "b_c", "r"], start=1):
        columns.append(_column_row("main", "t", name, i))
    columns.append(_column_row("main", "p", "id", 1))
    columns.append(_column_row("main", "q", "id", 1))
    return {"tables": tables, "columns": columns}


def _check_row(expr):
    return {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_a_check",
        "check_clause": expr,
    }


def _key_row(column, position, constraint_id=None, with_id=True):
    row = {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_a_b_c_key",
        "constraint_type": "UNIQUE",
        "column_name": column,
        "ordinal_position": position,
    }
    if with_id:
        row["constraint_id"] = constraint_id
    return row


def _fk_row(constraint_id, ref_table):
    return {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_r_id_fkey",
        "column_name": "r",
        "ordinal_position": 1,
        "ref_schema": "main",
        "ref_table": ref_table,
        "ref_column": "id",
        "on_delete": None,
        "on_update": None,
        "constraint_id": constraint_id,
    }


def _get_node(manifest, unique_id):
    nodes = field(manifest, "nodes")
    assert unique_id in nodes, sorted(nodes)
    return nodes[unique_id]


def test_constraints_with_shared_names_are_kept_apart():
    rows = _base_rows()
    rows["checks"] = [
        _check_row("a > 0"),
        _check_row("a < 9"),
        _check_row("a <> 5"),
    ]
    rows["key_constraints"] = [
        _key_row("a_b", 1, 6),
        _key_row("a", 1, 7),
        _key_row("c", 2, 6),
        _key_row("b_c", 2, 7),
    ]
    rows["foreign_keys"] = [
        _fk_row(10, "p"),
        _fk_row(11, "q"),
    ]

    manifest = dialect_core.BaseDialect().build_catalog(rows)
    node = _get_node(manifest, "table.main.t")

    checks = list(field(node, "checks"))
    assert len(checks) == 3
    assert [field(c, "name") for c in checks] == ["t_a_check"] * 3
    assert [field(c, "expression") for c in checks] == ["a > 0", "a < 9", "a <> 5"]

    uniques = list(field(node, "unique_keys"))
    assert len(uniques) == 2
    assert [field(u, "name") for u in uniques] == ["t_a_b_c_key"] * 2
    cols = sorted(tuple(field(u, "columns")) for u in uniques)
    assert cols == sorted([("a_b", "c"), ("a", "b_c")])

    fks = list(field(node, "foreign_keys"))
    assert len(fks) == 2
    assert [field(f, "name") for f in fks] == ["t_r_id_fkey"] * 2
    refs = sorted(field(f, "ref_unique_id") for f in fks)
    assert refs == ["table.main.p", "table.main.q"]


def test_missing_constraint_id_groups_rows_as_one_key():
    rows = _base_rows()
    rows["key_constraints"] = [
        _key_row("a_b", 1, with_id=False),
        _key_row("c", 2, with_id=False),
    ]

    manifest = dialect_core.BaseDialect().build_catalog(rows)
    node = _get_node(manifest, "table.main.t")

    uniques = list(field(node, "unique_keys"))
    assert len(uniques) == 1
    assert field(uniques[0], "name") == "t_a_b_c_key"
    assert list(field(uniques[0], "columns")) == ["a_b", "c"]