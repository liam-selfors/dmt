# hotdocs-criterion: sha256:b3ad161b310d435fd4e1a0c2c12a6f1892df069e9b1ded95e6fbcc855d108d90
import copy
import dataclasses

import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


_PG = []


def _pg_class():
    if not _PG:
        base = dialect_core.BaseDialect

        def fold_identifier(self, name):
            return name.lower()

        _PG.append(type("Pg", (base,), {"fold_identifier": fold_identifier}))
    return _PG[0]


def Pg():
    return _pg_class()()


def _rows(tables):
    """tables: list of (name, [columns], [(index_name, [cols])])."""
    rows = {"tables": [], "columns": [], "key_constraints": [],
            "foreign_keys": [], "checks": [], "indexes": []}
    for tname, cols, idxs in tables:
        rows["tables"].append({"table_schema": "shop", "table_name": tname,
                               "comment": None})
        for pos, c in enumerate(cols, start=1):
            rows["columns"].append({
                "table_schema": "shop", "table_name": tname, "column_name": c,
                "ordinal_position": pos, "data_type": "INTEGER",
                "is_nullable": "YES", "column_default": None, "comment": None,
                "is_identity": "NO",
            })
        for iname, icols in idxs:
            for pos, c in enumerate(icols, start=1):
                rows["indexes"].append({
                    "table_schema": "shop", "table_name": tname,
                    "index_name": iname, "is_unique": False,
                    "column_name": c, "ordinal_position": pos,
                })
    return rows


def _catalog(tables):
    return Pg().build_catalog(_rows(tables))


def _classes():
    cat = _catalog([("Tmpl", ["id"], [("ix_tmpl", ["id"])])])
    node = next(iter(field(cat, "nodes").values()))
    column_cls = type(field(node, "columns")[0])
    index_cls = type(field(node, "indexes")[0])
    return cat, type(node), column_cls, index_cls


def _desired(entities):
    """entities: list of (key, name, [columns], [(index_name, [cols])])."""
    template, node_cls, column_cls, index_cls = _classes()
    nodes = {}
    for key, name, cols, idxs in entities:
        uid = "entity.shop." + key
        nodes[uid] = node_cls(
            unique_id=uid, resource_type="entity", package="shop", name=name,
            database=None, schema="shop", source_name=None, description="",
            columns=[column_cls(name=c, type="integer") for c in cols],
            indexes=[index_cls(name=i, columns=list(ic)) for i, ic in idxs],
            original_file_path="models/shop.yml",
        )
    return dataclasses.replace(template, project_name="shop", nodes=nodes)


def _entities(manifest):
    out = {}
    for node in field(manifest, "nodes").values():
        if field(node, "resource_type") == "entity":
            out[field(node, "name").lower()] = node
    return out


def _col_names(node):
    return [field(c, "name") for c in field(node, "columns")]


def _main_desired():
    return _desired([
        ("customer", "Customer", ["id", "email", "Phone"], [("ix_email", ["email"])]),
        ("orders", "Orders", ["id", "Email"], []),
    ])


def test_align_names_respells_and_returns_stored_names_dialect():
    manifest = _main_desired()
    before = copy.deepcopy(manifest)
    catalog = _catalog([
        ("Customer", ["id", "Email"], [("Ix_Email", ["Email"])]),
        ("orders", ["id"], []),
    ])
    dialect = Pg()

    new_manifest, new_dialect = dialect_core.align_names(manifest, catalog, dialect)

    ents = _entities(new_manifest)
    assert set(ents) == {"customer", "orders"}
    customer = ents["customer"]
    orders = ents["orders"]
    assert field(customer, "name") == "Customer"
    assert field(orders, "name") == "orders"
    assert _col_names(customer) == ["id", "Email", "Phone"]
    indexes = field(customer, "indexes")
    assert len(indexes) == 1
    assert field(indexes[0], "name") == "Ix_Email"
    assert list(field(indexes[0], "columns")) == ["Email"]
    assert _col_names(orders) == ["id", "email"]

    # the given manifest is unchanged
    assert manifest == before

    # the returned dialect quotes exactly the stored names
    for name in ["Customer", "Email", "Ix_Email"]:
        assert new_dialect.quote_identifier(name) == '"' + name + '"'
    for name in ["id", "email", "Phone", "orders", "Orders", "shop",
                 "customer", "ix_email", "EMAIL", "CUSTOMER", "IX_EMAIL", "phone"]:
        assert dialect.quote_identifier(name) == name
        assert new_dialect.quote_identifier(name) == name


def test_align_names_returns_same_objects_when_nothing_folds_differently():
    manifest = _main_desired()
    catalog = _catalog([
        ("customer", ["id", "email"], [("ix_email", ["email"])]),
        ("orders", ["id"], []),
    ])
    dialect = Pg()
    new_manifest, new_dialect = dialect_core.align_names(manifest, catalog, dialect)
    assert new_manifest is manifest
    assert new_dialect is dialect


def _ambiguous_catalog():
    return _catalog([("Customer", ["id", "Email", "EMAIL"], [])])


def test_align_names_exact_match_wins_among_case_variants():
    manifest = _desired([("customer", "Customer", ["id", "EMAIL"], [])])
    new_manifest, _ = dialect_core.align_names(manifest, _ambiguous_catalog(), Pg())
    customer = _entities(new_manifest)["customer"]
    assert _col_names(customer) == ["id", "EMAIL"]


def test_align_names_ambiguous_case_insensitive_match_raises():
    manifest = _desired([("customer", "Customer", ["id", "email"], [])])
    with pytest.raises(ValueError) as excinfo:
        dialect_core.align_names(manifest, _ambiguous_catalog(), Pg())
    message = str(excinfo.value)
    assert "Email" in message
    assert "EMAIL" in message