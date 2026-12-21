# hotdocs-criterion: sha256:8ef180cbec8e7588dd2b2dd0bec71de2d883b931c323b6e4da38d94d01350691
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path
from typing import Any, Optional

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


def _candidate_roots():
    roots = []
    here = Path(dialect_bigquery.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            roots.append(p.parent)
        roots.append(p)
    cwd = Path(os.getcwd()).resolve()
    roots.append(cwd)
    roots.extend(cwd.parents)
    for entry in sys.path:
        try:
            ep = Path(entry or ".").resolve()
        except Exception:
            continue
        roots.append(ep)
        roots.extend(ep.parents)
    seen = []
    for r in roots:
        if r not in seen:
            seen.append(r)
    return seen


def _find_dependency_path(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        base = root / "gen" / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


@dataclasses.dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Any = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: Any = None


@dataclasses.dataclass
class _KeyConstraint:
    name: Optional[str] = None
    columns: list = dataclasses.field(default_factory=list)
    enforcement: str = "auto"


@dataclasses.dataclass
class _Grant:
    privilege: Optional[str] = None
    to: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class _Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Any = None
    schema: Optional[str] = None
    source_name: Any = None
    description: str = ""
    subject_area: Any = None
    tags: list = dataclasses.field(default_factory=list)
    owner: Any = None
    meta: dict = dataclasses.field(default_factory=dict)
    columns: list = dataclasses.field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dataclasses.field(default_factory=list)
    foreign_keys: list = dataclasses.field(default_factory=list)
    checks: list = dataclasses.field(default_factory=list)
    indexes: list = dataclasses.field(default_factory=list)
    physical: dict = dataclasses.field(default_factory=dict)
    grants: list = dataclasses.field(default_factory=list)
    renamed_from: Any = None
    original_file_path: Any = None


class _FallbackTypes:
    Column = _Column
    KeyConstraint = _KeyConstraint
    Grant = _Grant
    Node = _Node


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and all(
        hasattr(existing, n) for n in ("Column", "Node", "KeyConstraint", "Grant")
    ):
        return existing
    path = _find_dependency_path("manifest-types")
    if path is not None:
        return load_module(str(path), "manifest_types")
    return _FallbackTypes


def _is_unsupported(exc):
    return any(cls.__name__ == "UnsupportedOperation" for cls in type(exc).__mro__)


def test_ac_bq_004_overridden_renderers():
    d = dialect_bigquery.dialect()
    mt = _manifest_types()

    col_a = mt.Column(name="a", type="string", nullable=True)
    col_b = mt.Column(name="b", type="bigint", nullable=False)
    select_grant = mt.Grant(privilege="select", to=["group:analysts@x.com"])
    all_grant = mt.Grant(privilege="all", to=["user:etl@x.com"])
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[col_a, col_b],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["b"]),
        grants=[select_grant, all_grant],
        original_file_path="models/orders.yml",
    )

    # add_column(b): non-nullable column is unsupported
    with pytest.raises(ValueError) as exc_info:
        d.add_column(node, col_b)
    assert _is_unsupported(exc_info.value)

    # add_column(a)
    assert list(d.add_column(node, col_a)) == [
        "ALTER TABLE core.orders ADD COLUMN a STRING"
    ]

    # alter_column_nullable making a non-nullable is unsupported
    a_not_null = mt.Column(name="a", type="string", nullable=False)
    with pytest.raises(ValueError) as exc_info2:
        d.alter_column_nullable(node, a_not_null)
    assert _is_unsupported(exc_info2.value)

    # drop_constraint(primary_key)
    assert list(d.drop_constraint(node, "primary_key", "pk_orders")) == [
        "ALTER TABLE core.orders DROP PRIMARY KEY"
    ]

    # comment_column(a with description "x")
    a_described = mt.Column(name="a", type="string", nullable=True, description="x")
    assert list(d.comment_column(node, a_described)) == [
        "ALTER TABLE core.orders ALTER COLUMN a SET OPTIONS (description='x')"
    ]

    # grant
    assert list(d.grant(node, select_grant)) == [
        'GRANT `roles/bigquery.dataViewer` ON TABLE core.orders TO "group:analysts@x.com"'
    ]
    assert list(d.grant(node, all_grant)) == [
        'GRANT `roles/bigquery.dataEditor` ON TABLE core.orders TO "user:etl@x.com"'
    ]