# hotdocs-criterion: sha256:dfa78713db5d159a3103921981847a1b2d02aa90be036d4e272aa205287cf9d6
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_bigquery


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(mt, name, type_text, nullable, description=""):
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


def _build_node(mt):
    col_a = _column(mt, "a", "string", True)
    col_b = _column(mt, "b", "bigint", False)
    grants = [
        mt.Grant(privilege="select", to=["group:analysts@x.com"]),
        mt.Grant(privilege="all", to=["user:etl@x.com"]),
    ]
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[col_a, col_b],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=grants,
        renamed_from=None,
        original_file_path="models/orders.yml",
    )
    return node, col_a, col_b, grants


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


def test_ac_bq_004_renderer_overrides():
    mt = _load_dependency("manifest-types")
    d = dialect_bigquery.dialect()
    node, col_a, col_b, grants = _build_node(mt)

    # add_column(b): non-nullable column is unsupported
    with pytest.raises(ValueError) as exc_info:
        d.add_column(node, col_b)
    assert _is_unsupported(exc_info.value)

    # add_column(a)
    assert list(d.add_column(node, col_a)) == [
        "ALTER TABLE core.orders ADD COLUMN a STRING"
    ]

    # alter_column_nullable for a made non-nullable
    a_not_null = _column(mt, "a", "string", False)
    with pytest.raises(ValueError) as exc_info2:
        d.alter_column_nullable(node, a_not_null)
    assert _is_unsupported(exc_info2.value)

    # drop_constraint(primary_key)
    assert list(d.drop_constraint(node, "primary_key", "pk_orders")) == [
        "ALTER TABLE core.orders DROP PRIMARY KEY"
    ]

    # comment_column(a with description "x")
    a_described = _column(mt, "a", "string", True, description="x")
    assert list(d.comment_column(node, a_described)) == [
        "ALTER TABLE core.orders ALTER COLUMN a SET OPTIONS (description='x')"
    ]

    # grant
    statements = []
    for g in grants:
        statements.extend(d.grant(node, g))
    assert statements == [
        'GRANT `roles/bigquery.dataViewer` ON TABLE core.orders TO "group:analysts@x.com"',
        'GRANT `roles/bigquery.dataEditor` ON TABLE core.orders TO "user:etl@x.com"',
    ]