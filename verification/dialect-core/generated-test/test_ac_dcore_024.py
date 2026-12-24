# hotdocs-criterion: sha256:32e943ad6e2c74af0e8b321a5096a7590834af95e9ac451cfbfe81cecafcc92d
import copy

import pytest


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def set_field(value, name, new):
    if isinstance(value, dict):
        value[name] = new
    else:
        setattr(value, name, new)


def core():
    import dialect_core
    return dialect_core


def pg_class():
    dc = core()

    class Pg(dc.BaseDialect):
        def fold_identifier(self, name):
            return name.lower()

    return Pg


def rows_for(tables):
    rows = {"tables": [], "columns": [], "indexes": []}
    for name, cols, idx in tables:
        rows["tables"].append({"table_schema": "shop", "table_name": name, "comment": None})
        for pos, col in enumerate(cols, start=1):
            rows["columns"].append({
                "table_schema": "shop", "table_name": name, "column_name": col,
                "ordinal_position": pos, "data_type": "BIGINT", "is_nullable": "YES",
                "column_default": None, "comment": None, "is_identity": "NO",
            })
        for index_name, index_cols in idx:
            for pos, col in enumerate(index_cols, start=1):
                rows["indexes"].append({
                    "table_schema": "shop", "table_name": name, "index_name": index_name,
                    "is_unique": False, "column_name": col, "ordinal_position": pos,
                })
    return rows


def catalog(tables):
    return core().BaseDialect().build_catalog(rows_for(tables))


def desired_manifest(tables):
    m = catalog(tables)
    set_field(m, "project_name", "shop")
    rekeyed = {}
    for n in list(field(m, "nodes").values()):
        uid = "entity.shop." + field(n, "name").lower()
        set_field(n, "unique_id", uid)
        set_field(n, "resource_type", "entity")
        set_field(n, "package", "shop")
        set_field(n, "original_file_path", "models/shop.yml")
        rekeyed[uid] = n
    set_field(m, "nodes", rekeyed)
    return m


def nodes_by_lower_name(m):
    out = {}
    for n in field(m, "nodes").values():
        out[field(n, "name").lower()] = n
    return out


def col_names(n):
    return [field(c, "name") for c in field(n, "columns")]


def test_align_names_respells_and_records_stored_names():
    dc = core()
    Pg = pg_class()
    cat = catalog([
        ("Customer", ["id", "Email"], [("Ix_Email", ["Email"])]),
        ("orders", ["id"], []),
    ])
    desired = desired_manifest([
        ("Customer", ["id", "email", "Phone"], [("ix_email", ["email"])]),
        ("Orders", ["id", "Email"], []),
    ])
    before = copy.deepcopy(desired)
    dialect = Pg()

    result = dc.align_names(desired, cat, dialect)
    new_manifest, new_dialect = result[0], result[1]

    by_name = nodes_by_lower_name(new_manifest)
    assert set(by_name) == {"customer", "orders"}
    cust = by_name["customer"]
    orders = by_name["orders"]
    assert field(cust, "name") == "Customer"
    assert field(orders, "name") == "orders"
    assert col_names(cust) == ["id", "Email", "Phone"]
    idxs = field(cust, "indexes")
    assert len(idxs) == 1
    assert field(idxs[0], "name") == "Ix_Email"
    assert list(field(idxs[0], "columns")) == ["Email"]
    assert col_names(orders) == ["id", "email"]

    # the given manifest is unchanged
    assert desired == before
    assert new_manifest is not desired

    # the returned dialect quotes exactly the stored names
    for name in ["Customer", "Email", "Ix_Email"]:
        assert new_dialect.quote_identifier(name) == '"' + name + '"', name
    base = Pg()
    for name in ["shop", "orders", "Orders", "id", "email", "Phone", "ix_email",
                 "customer", "Foo", "Order_Line"]:
        assert base.quote_identifier(name) == name, name
        assert new_dialect.quote_identifier(name) == base.quote_identifier(name), name


def test_align_names_returns_given_objects_when_nothing_folds_differently():
    dc = core()
    Pg = pg_class()
    cat = catalog([
        ("customer", ["id", "email"], [("ix_email", ["email"])]),
        ("orders", ["id"], []),
    ])
    desired = desired_manifest([
        ("Customer", ["id", "email", "Phone"], [("ix_email", ["email"])]),
        ("Orders", ["id", "Email"], []),
    ])
    dialect = Pg()
    result = dc.align_names(desired, cat, dialect)
    assert result[0] is desired
    assert result[1] is dialect


def two_case_catalog():
    cat = catalog([("Customer", ["id"], [])])
    nodes = field(cat, "nodes")
    original = list(nodes.values())[0]
    upper = copy.deepcopy(original)
    set_field(upper, "name", "CUSTOMER")
    uid = field(original, "unique_id") + "__upper"
    set_field(upper, "unique_id", uid)
    new_nodes = dict(nodes)
    new_nodes[uid] = upper
    set_field(cat, "nodes", new_nodes)
    return cat


def test_align_names_case_variants_in_catalog():
    dc = core()
    Pg = pg_class()
    cat = two_case_catalog()
    names = sorted(field(n, "name") for n in field(cat, "nodes").values())
    assert names == ["CUSTOMER", "Customer"]

    exact = desired_manifest([("Customer", ["id"], [])])
    result = dc.align_names(exact, cat, Pg())
    out_names = [field(n, "name") for n in field(result[0], "nodes").values()]
    assert out_names == ["Customer"]

    ambiguous = desired_manifest([("customer", ["id"], [])])
    with pytest.raises(ValueError) as excinfo:
        dc.align_names(ambiguous, cat, Pg())
    message = str(excinfo.value)
    assert "Customer" in message
    assert "CUSTOMER" in message