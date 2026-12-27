# hotdocs-criterion: sha256:14f84630464cad54f1edc65a66a11c6f5cc968a10e9f88e022d8f6f989303fe6
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column_row(name, position, default):
    return {
        "table_schema": "shop",
        "table_name": "t",
        "column_name": name,
        "ordinal_position": position,
        "data_type": "VARCHAR",
        "is_nullable": "YES",
        "column_default": default,
        "comment": None,
        "is_identity": "NO",
        "enum_labels": None,
        "generated": None,
    }


def _entry(item):
    return {
        "kind": field(item, "kind"),
        "name": field(item, "name"),
        "reason": field(item, "reason"),
    }


def test_ac_dcore_030_defaults_with_backslash_or_line_break_are_unmodelled():
    defaults = [
        ("a", "('a\\b'::text || 'c'::text)"),
        ("b", "'a\\b'::text"),
        ("c", "('a' || 'b')"),
        ("d", "('one\ntwo' || 'c')"),
        ("e", None),
    ]
    rows = {
        "tables": [{"table_schema": "shop", "table_name": "t", "comment": None}],
        "columns": [
            _column_row(name, i + 1, default)
            for i, (name, default) in enumerate(defaults)
        ],
    }

    catalog = dialect_core.BaseDialect().build_catalog(rows)

    nodes = field(catalog, "nodes")
    matches = [
        n
        for n in nodes.values()
        if str(field(n, "schema")).lower() == "shop"
        and str(field(n, "name")).lower() == "t"
    ]
    assert len(matches) == 1
    node = matches[0]

    meta = field(node, "meta")
    assert "unmodelled" in meta
    unmodelled = [_entry(item) for item in meta["unmodelled"]]

    reason = "its SQL has a string with a backslash or a line break"
    assert unmodelled == [
        {"kind": "default", "name": "a", "reason": reason},
        {"kind": "default", "name": "d", "reason": reason},
    ]