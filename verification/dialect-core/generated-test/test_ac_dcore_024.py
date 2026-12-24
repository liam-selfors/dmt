# hotdocs-criterion: sha256:d2ffe2ce6121bb43995c9224e756b2b45b7add4e01b4e12d6207ae5377800ffb
import copy
import dataclasses

import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


_PG_CLASS = []


def _pg_class():
    if not _PG_CLASS:
        base = getattr(dialect_core, "BaseDialect")

        class Pg(base):
            def fold_identifier(self, name):
                return name.lower()

        _PG_CLASS.append(Pg)
    return _PG_CLASS[0]


def Pg():
    return _pg_class()(quoting=False)


def _template():
    """Build a template catalog through the component's own build_catalog,
    so every manifest-types class comes from the copy dialect_core uses."""
    rows = {
        "tables": [
            {"table_schema": "shop", "table_name": "tmpl", "comment": None},
        ],
        "columns": [
            {
                "table_schema": "shop",
                "table_name": "tmpl",
                "column_name": "c",
                "ordinal_position": 1,
                "data_type": "INTEGER",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            },
        ],
        "indexes": [
            {
                "table_schema": "shop",
                "table_name": "tmpl",
                "index_name": "ix_tmpl",
                "is_unique": False,
                "column_name": "c",
                "ordinal_position": 1,
            },
        ],
    }
    catalog = dialect_core.BaseDialect().build_catalog(rows)
    nodes = list(field(catalog, "nodes").values())
    assert len(nodes) == 1
    node = nodes[0]
    column = field(node, "columns")[0]
    index = field(node, "indexes")[0]
    return catalog, node, column, index


def _col(template_column, name):
    return dataclasses.replace(template_column, name=name, meta={})


def _idx(template_index, name, columns):
    return dataclasses.replace(template_index, name=name, columns=list(columns), unique=False)


def _table(name, columns, indexes=()):
    _, node, column, index = _template()
    return dataclasses.replace(
        node,
        unique_id="table.shop." + name,
        name=name,
        schema="shop",
        columns=[_col(column, c) for c in columns],
        indexes=[_idx(index, i[0], i[1]) for i in indexes],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        meta={},
    )


def _entity(name, columns, indexes=()):
    _, node, column, index = _template()
    return dataclasses.replace(
        node,
        unique_id="entity.shop." + name.lower(),
        resource_type="entity",
        package="shop",
        name=name,
        schema="shop",
        columns=[_col(column, c) for c in columns],
        indexes=[_idx(index, i[0], i[1]) for i in indexes],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        meta={},
        original_file_path="models/" + name.lower() + ".yml",
    )


def _manifest(nodes, project_name):
    catalog, _, _, _ = _template()
    return dataclasses.replace(
        catalog,
        project_name=project_name,
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def _catalog(tables):
    return _manifest(tables, None)


def _desired():
    return _manifest(
        [
            _entity("Customer", ["id", "email", "Phone"], [("ix_email", ["email"])]),
            _entity("Orders", ["id", "Email"]),
        ],
        "shop",
    )


def _nodes_by_name(manifest):
    return {field(n, "name"): n for n in field(manifest, "nodes").values()}


def test_align_names_respells_and_quotes_stored_names():
    catalog = _catalog(
        [
            _table("Customer", ["id", "Email"], [("Ix_Email", ["Email"])]),
            _table("orders", ["id"]),
        ]
    )
    manifest = _desired()
    before = copy.deepcopy(manifest)
    dialect = Pg()

    result = dialect_core.align_names(manifest, catalog, dialect)
    new_manifest, new_dialect = result[0], result[1]

    nodes = _nodes_by_name(new_manifest)
    assert sorted(nodes) == ["Customer", "orders"]

    customer = nodes["Customer"]
    assert [field(c, "name") for c in field(customer, "columns")] == ["id", "Email", "Phone"]
    indexes = field(customer, "indexes")
    assert len(indexes) == 1
    assert field(indexes[0], "name") == "Ix_Email"
    assert list(field(indexes[0], "columns")) == ["Email"]

    orders = nodes["orders"]
    assert [field(c, "name") for c in field(orders, "columns")] == ["id", "email"]

    # The given manifest is unchanged.
    assert manifest == before
    assert new_manifest is not manifest

    # The returned dialect quotes exactly the stored names.
    assert new_dialect.quote_identifier("Customer") == '"Customer"'
    assert new_dialect.quote_identifier("Email") == '"Email"'
    assert new_dialect.quote_identifier("Ix_Email") == '"Ix_Email"'
    for name in [
        "customer", "CUSTOMER", "email", "EMAIL", "ix_email", "id", "Phone",
        "phone", "orders", "Orders", "shop", "Shop",
    ]:
        assert new_dialect.quote_identifier(name) == dialect.quote_identifier(name), name
        assert new_dialect.quote_identifier(name) == name, name


def test_align_names_returns_given_objects_when_nothing_folds_differently():
    catalog = _catalog(
        [
            _table("customer", ["id", "email"], [("ix_email", ["email"])]),
            _table("orders", ["id"]),
        ]
    )
    manifest = _desired()
    dialect = Pg()

    result = dialect_core.align_names(manifest, catalog, dialect)
    assert result[0] is manifest
    assert result[1] is dialect


def _ambiguous_catalog():
    return _catalog(
        [
            _table("Customer", ["id"]),
            _table("CUSTOMER", ["id"]),
        ]
    )


def test_align_names_exact_match_wins_over_case_insensitive_matches():
    manifest = _manifest([_entity("Customer", ["id"])], "shop")
    result = dialect_core.align_names(manifest, _ambiguous_catalog(), Pg())
    names = [field(n, "name") for n in field(result[0], "nodes").values()]
    assert names == ["Customer"]


def test_align_names_raises_on_ambiguous_case_insensitive_matches():
    manifest = _manifest([_entity("customer", ["id"])], "shop")
    with pytest.raises(ValueError) as info:
        dialect_core.align_names(manifest, _ambiguous_catalog(), Pg())
    message = str(info.value)
    assert "Customer" in message
    assert "CUSTOMER" in message