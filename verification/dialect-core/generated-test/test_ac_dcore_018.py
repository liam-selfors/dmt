# hotdocs-criterion: sha256:fdbdc3e1da986f6ce4d10c896c5a99ae266ae0456224622a839c8e49044adb73
"""AC-DCORE-018: build_catalog keeps every constraint of a table even when
several share one name (R-DCORE-011)."""

import pytest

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


def _base_rows():
    columns = [
        _column_row("main", "t", name, i + 1)
        for i, name in enumerate(["a_b", "c", "a", "b_c", "r"])
    ]
    columns.append(_column_row("main", "p", "id", 1))
    columns.append(_column_row("main", "q", "id", 1))
    return {
        "tables": [
            _table_row("main", "t"),
            _table_row("main", "p"),
            _table_row("main", "q"),
        ],
        "columns": columns,
    }


def _node(manifest, unique_id):
    nodes = field(manifest, "nodes")
    assert unique_id in nodes, sorted(nodes)
    return nodes[unique_id]


def test_constraints_sharing_a_name_are_all_kept():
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
    node = _node(manifest, "table.main.t")

    checks = list(field(node, "checks"))
    assert len(checks) == 3
    assert [field(c, "name") for c in checks] == ["t_a_check"] * 3
    assert [field(c, "expression") for c in checks] == ["a > 0", "a < 9", "a <> 5"]

    assert field(node, "primary_key") is None

    keys = list(field(node, "unique_keys"))
    assert len(keys) == 2
    assert [field(k, "name") for k in keys] == ["t_a_b_c_key"] * 2
    assert sorted(list(field(k, "columns")) for k in keys) == sorted(
        [["a_b", "c"], ["a", "b_c"]]
    )

    fks = list(field(node, "foreign_keys"))
    assert len(fks) == 2
    assert [field(f, "name") for f in fks] == ["t_r_id_fkey"] * 2
    assert sorted(field(f, "ref_unique_id") for f in fks) == [
        "table.main.p",
        "table.main.q",
    ]
    for f in fks:
        assert list(field(f, "columns")) == ["r"]
        assert list(field(f, "referenced_columns")) == ["id"]


@pytest.mark.parametrize("with_id", [False, True], ids=["absent", "null"])
def test_missing_constraint_id_groups_rows_into_one_key(with_id):
    rows = _base_rows()
    rows["key_constraints"] = [
        _key_row("a_b", 1, None, with_id=with_id),
        _key_row("c", 2, None, with_id=with_id),
    ]

    manifest = dialect_core.BaseDialect().build_catalog(rows)
    node = _node(manifest, "table.main.t")

    keys = list(field(node, "unique_keys"))
    assert len(keys) == 1
    assert field(keys[0], "name") == "t_a_b_c_key"
    assert list(field(keys[0], "columns")) == ["a_b", "c"]