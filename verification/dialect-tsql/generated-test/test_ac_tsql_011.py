# hotdocs-criterion: sha256:c06e003dc0e9ed3e2d3d8e7eb1eb8487cd9f021de34de976ee9a48278bfc3ea2
"""AC-TSQL-011 (covers R-TSQL-003): T-SQL renderer overrides."""
import importlib.util
import sys
from pathlib import Path

import dialect_tsql


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _column(mt, name, type_text, nullable, description):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=nullable,
        default=None,
        identity=False,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _node(mt, columns):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="it's",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


def ARGS(v):
    return (
        "@name = N'MS_Description', @value = N'" + v + "', "
        "@level0type = N'SCHEMA', @level0name = N'core', "
        "@level1type = N'TABLE', @level1name = N'orders'"
    )


def test_ac_tsql_011_tsql_renderers():
    import sqlglot

    mt = _manifest_types()
    s = dialect_tsql.dialect("sqlserver")
    y = dialect_tsql.dialect("synapse")

    a = _column(mt, "amount", "decimal(10,2)", False, "Total")
    a2 = _column(mt, "amount", "decimal(12,2)", True, "")
    o = _node(mt, [a])

    statements = []

    alter_expected = ["ALTER TABLE core.orders ALTER COLUMN amount DECIMAL(12,2) NULL"]
    got = s.alter_column_nullable(o, a2)
    assert list(got) == alter_expected
    statements += list(got)
    got = s.alter_column_type(o, a2, old=a)
    assert list(got) == alter_expected
    statements += list(got)

    got = s.rename_table(o, "orders_v2")
    assert list(got) == ["EXEC sp_rename 'core.orders', 'orders_v2'"]
    statements += list(got)
    got = y.rename_table(o, "orders_v2")
    assert list(got) == ["RENAME OBJECT core.orders TO orders_v2"]
    statements += list(got)

    got = s.rename_column(o, "amount", "total")
    assert list(got) == ["EXEC sp_rename 'core.orders.amount', 'total', 'COLUMN'"]
    statements += list(got)

    table_args = ARGS("it''s")
    expected_table = (
        "IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = "
        "OBJECT_ID('core.orders') AND minor_id = 0 AND name = N'MS_Description') "
        "BEGIN EXEC sp_updateextendedproperty " + table_args + " END "
        "ELSE BEGIN EXEC sp_addextendedproperty " + table_args + " END"
    )
    got = s.comment_table(o)
    assert list(got) == [expected_table]
    statements += list(got)

    col_args = ARGS("Total") + ", @level2type = N'COLUMN', @level2name = N'amount'"
    expected_col = (
        "IF EXISTS (SELECT 1 FROM sys.extended_properties WHERE major_id = "
        "OBJECT_ID('core.orders') AND minor_id = "
        "COLUMNPROPERTY(OBJECT_ID('core.orders'), 'amount', 'ColumnId') "
        "AND name = N'MS_Description') "
        "BEGIN EXEC sp_updateextendedproperty " + col_args + " END "
        "ELSE BEGIN EXEC sp_addextendedproperty " + col_args + " END"
    )
    got = s.comment_column(o, a)
    assert list(got) == [expected_col]
    statements += list(got)

    got = s.limit_query("SELECT 1", 5)
    assert got == "SELECT TOP 5 * FROM (SELECT 1) dmt_s"
    statements.append(got)

    got = s.grant(o, {"privilege": "all", "to": ["a]b"]})
    assert list(got) == ["GRANT SELECT, INSERT, UPDATE, DELETE ON core.orders TO [a]]b]"]
    statements += list(got)
    got = s.grant(o, {"privilege": "select", "to": ["bi"]})
    assert list(got) == ["GRANT SELECT ON core.orders TO [bi]"]
    statements += list(got)

    for stmt in statements:
        parsed = sqlglot.parse(stmt, read="tsql")
        assert parsed, stmt