# hotdocs-criterion: sha256:c474d937aa82578e469fe14f601eca11e878efa372e9710dc436388b2c8335e9
import copy

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(table, name, pos):
    return {
        "table_schema": "main",
        "table_name": table,
        "column_name": name,
        "ordinal_position": pos,
        "data_type": "INTEGER",
        "is_nullable": "YES",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }


def _key(column, pos, constraint_id=None, with_id=True):
    row = {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_a_b_c_key",
        "constraint_type": "UNIQUE",
        "column_name": column,
        "ordinal_position": pos,
    }
    if with_id:
        row["constraint_id"] = constraint_id
    return row


def _fk(constraint_id, ref_table):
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


def _check(expr):
    return {
        "table_schema": "main",
        "table_name": "t",
        "constraint_name": "t_a_check",
        "check_clause": expr,
    }


def _base_rows():
    return {
        "tables": [
            {"table_schema": "main", "table_name": "t", "comment": None},
            {"table_schema": "main", "table_name": "p", "comment": None},
            {"table_schema": "main", "table_name": "q", "comment": None},
        ],
        "columns": [
            _column("t", "a_b", 1),
            _column("t", "c", 2),
            _column("t", "a", 3),
            _column("t", "b_c", 4),
            _column("t", "r", 5),
            _column("p", "id", 1),
            _column("q", "id", 1),
        ],
    }


def _table_t(manifest):
    nodes = field(manifest, "nodes")
    assert "table.main.t" in nodes
    return nodes["table.main.t"]


def test_constraints_with_shared_names_are_kept_apart():
    rows = _base_rows()
    rows["checks"] = [_check("a > 0"), _check("a < 9"), _check("a <> 5")]
    rows["key_constraints"] = [
        _key("a_b", 1, 6),
        _key("a", 1, 7),
        _key("c", 2, 6),
        _key("b_c", 2, 7),
    ]
    rows["foreign_keys"] = [_fk(10, "p"), _fk(11, "q")]

    manifest = dialect_core.BaseDialect().build_catalog(rows)
    t = _table_t(manifest)

    checks = list(field(t, "checks"))
    assert len(checks) == 3
    assert [field(c, "name") for c in checks] == ["t_a_check"] * 3
    assert [field(c, "expression") for c in checks] == ["a > 0", "a < 9", "a <> 5"]

    uks = list(field(t, "unique_keys"))
    assert len(uks) == 2
    assert all(field(k, "name") == "t_a_b_c_key" for k in uks)
    cols = sorted(list(field(k, "columns")) for k in uks)
    assert cols == sorted([["a_b", "c"], ["a", "b_c"]])

    fks = list(field(t, "foreign_keys"))
    assert len(fks) == 2
    assert all(field(f, "name") == "t_r_id_fkey" for f in fks)
    assert sorted(field(f, "ref_unique_id") for f in fks) == [
        "table.main.p",
        "table.main.q",
    ]
    for f in fks:
        assert list(field(f, "columns")) == ["r"]
        assert list(field(f, "referenced_columns")) == ["id"]


def test_unique_key_rows_without_constraint_id_form_one_key():
    rows = _base_rows()
    rows["key_constraints"] = [
        _key("a_b", 1, with_id=False),
        _key("c", 2, with_id=False),
    ]

    manifest = dialect_core.BaseDialect().build_catalog(copy.deepcopy(rows))
    t = _table_t(manifest)

    uks = list(field(t, "unique_keys"))
    assert len(uks) == 1
    assert field(uks[0], "name") == "t_a_b_c_key"
    assert list(field(uks[0], "columns")) == ["a_b", "c"]