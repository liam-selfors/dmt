# hotdocs-criterion: sha256:2dc4e0c36f35758628d98ef68a620f18aa49a9baca99a82933f744bfdf4563ef
import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _col(table, name, pos, data_type, generated=None):
    return {
        "table_schema": "shop",
        "table_name": table,
        "column_name": name,
        "ordinal_position": pos,
        "data_type": data_type,
        "is_nullable": "YES",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
        "enum_labels": None,
        "generated": generated,
    }


def _key(table, name, ctype, cols):
    return [
        {
            "table_schema": "shop",
            "table_name": table,
            "constraint_name": name,
            "constraint_type": ctype,
            "column_name": c,
            "ordinal_position": i + 1,
        }
        for i, c in enumerate(cols)
    ]


def _fk(name, cols, ref_schema, ref_table, ref_cols):
    return [
        {
            "table_schema": "shop",
            "table_name": "t",
            "constraint_name": name,
            "column_name": c,
            "ordinal_position": i + 1,
            "ref_schema": ref_schema,
            "ref_table": ref_table,
            "ref_column": rc,
            "on_delete": "NO ACTION",
            "on_update": "NO ACTION",
        }
        for i, (c, rc) in enumerate(zip(cols, ref_cols))
    ]


def _check(name, clause, columns):
    row = {
        "table_schema": "shop",
        "table_name": "t",
        "constraint_name": name,
        "check_clause": clause,
    }
    if columns is not None:
        row["columns"] = columns
    return row


def _ix(name, column, pos, unmodelled=None):
    return {
        "table_schema": "shop",
        "table_name": "t",
        "index_name": name,
        "is_unique": False,
        "column_name": column,
        "ordinal_position": pos,
        "method": None,
        "opclass": None,
        "unmodelled": unmodelled,
    }


def _rows():
    columns = [
        _col("p", "a", 1, "integer"),
        _col("p", "b", 2, "integer"),
        _col("p", "c", 3, "integer"),
        _col("p", "n", 4, "numeric(10,2)"),
        _col("p", "g", 5, "integer", generated="(a * 2)"),
        _col("t", "id", 1, "integer"),
        _col("t", "x", 2, "integer"),
        _col("t", "y", 3, "integer"),
        _col("t", "label", 4, "varchar"),
        _col("t", "ip", 5, "inet"),
    ]
    keys = (
        _key("p", "pk_p", "PRIMARY KEY", ["a", "b"])
        + _key("p", "uq_c", "UNIQUE", ["c"])
        + _key("p", "uq_g", "UNIQUE", ["g"])
        + _key("p", "uq_n", "UNIQUE", ["n"])
        + _key("t", "pk_t", "PRIMARY KEY", ["id", "ip"])
    )
    fks = (
        _fk("fk_ok", ["x", "y"], "shop", "p", ["a", "b"])
        + _fk("fk_c", ["x"], "shop", "p", ["c"])
        + _fk("fk_order", ["y", "x"], "shop", "p", ["b", "a"])
        + _fk("fk_g", ["x"], "shop", "p", ["g"])
        + _fk("fk_n", ["x"], "shop", "p", ["n"])
        + _fk("fk_far", ["x"], "auth", "users", ["id"])
        + _fk("fk_ip", ["ip"], "shop", "p", ["c"])
    )
    checks = [
        _check("ck_x", "x > 0", ["x"]),
        _check("ck_ip", "x > 0 OR ip IS NULL", ["x", "ip"]),
        _check("ck-dash", "x < 100", ["x"]),
        _check("ck_old", "1 = 1", None),
    ]
    indexes = [
        _ix("ix_x", "x", 1),
        _ix("ix_lower", "x", 1),
        _ix("ix_lower", None, 2),
        _ix("ix_part", "x", 1, "an expression or partial index can't be modelled yet"),
        _ix("ix_gone", "lower(label", 1),
        _ix("ix_ip", "ip", 1),
        _ix("ix_why", "x", 1, "an exclusion constraint can't be modelled yet"),
    ]
    return {
        "tables": [
            {"table_schema": "shop", "table_name": "p", "comment": None},
            {"table_schema": "shop", "table_name": "t", "comment": None},
        ],
        "columns": columns,
        "key_constraints": keys,
        "foreign_keys": fks,
        "checks": checks,
        "indexes": indexes,
    }


def _find(catalog, name):
    nodes = field(catalog, "nodes")
    for node in nodes.values():
        if str(field(node, "schema")).lower() == "shop" and field(node, "name") == name:
            return node
    raise AssertionError("no node for shop." + name + " in " + repr(list(nodes)))


def _unmodelled(node):
    meta = field(node, "meta")
    items = meta["unmodelled"] if isinstance(meta, dict) else getattr(meta, "unmodelled")
    return [(field(i, "kind"), field(i, "name"), field(i, "reason")) for i in items]


USES_IP = "it uses the column ip, which can't be modelled"
EXPR = "an expression or partial index can't be modelled yet"


def test_ac_dcore_029_unmodelled_listing():
    catalog = dialect_core.BaseDialect().build_catalog(_rows())
    p = _find(catalog, "p")
    t = _find(catalog, "t")

    assert _unmodelled(p) == [
        ("column", "g", "a generated column can't be modelled yet"),
        ("unique", "uq_g", "it uses the column g, which can't be modelled"),
    ]

    assert _unmodelled(t) == [
        ("column", "ip", "type inet can't be modelled yet"),
        ("primary_key", "pk_t", USES_IP),
        ("foreign_key", "fk_order", "shop.p has no primary or unique key on (b, a)"),
        ("foreign_key", "fk_g", "shop.p has no primary or unique key on (g)"),
        ("foreign_key", "fk_n", "type integer can't reference type decimal(10,2)"),
        (
            "foreign_key",
            "fk_far",
            "the table it references, auth.users, isn't in the imported schemas or can't be modelled",
        ),
        ("foreign_key", "fk_ip", USES_IP),
        ("check", "ck_ip", USES_IP),
        ("check", "ck-dash", "its name can't be used in a model"),
        ("index", "ix_lower", EXPR),
        ("index", "ix_part", EXPR),
        ("index", "ix_gone", EXPR),
        ("index", "ix_ip", USES_IP),
        ("index", "ix_why", "an exclusion constraint can't be modelled yet"),
    ]

    assert [field(i, "name") for i in field(t, "indexes")] == ["ix_x"]

    pk = field(t, "primary_key")
    assert pk is not None
    assert field(pk, "name") == "pk_t"

    assert sorted(field(fk, "name") for fk in field(t, "foreign_keys")) == sorted(
        ["fk_ok", "fk_c", "fk_order", "fk_g", "fk_n", "fk_far", "fk_ip"]
    )
    assert len(field(t, "foreign_keys")) == 7

    assert sorted(field(ck, "name") for ck in field(t, "checks")) == sorted(
        ["ck_x", "ck_ip", "ck-dash", "ck_old"]
    )
    assert len(field(t, "checks")) == 4