# hotdocs-criterion: sha256:4986c5873bfd76945a5009a1a4578756ee0c173e1ad4750aab6ea6a96bd7cc56
"""AC-DCORE-009: integrity_query returns the DialectProtocol query for each kind."""
import dataclasses
import importlib.util
import os
import sys
import types
from pathlib import Path
from typing import Any, Optional

import pytest
import sqlglot

import dialect_core


_REQUIRED = ("Node", "Column", "Manifest", "KeyConstraint", "ForeignKey", "Check")


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _has_types(obj):
    try:
        return all(hasattr(obj, name) for name in _REQUIRED)
    except Exception:
        return False


def _from_loaded_modules():
    # The component shares one copy of each dependency; prefer that copy.
    if _has_types(dialect_core):
        return dialect_core
    try:
        values = list(vars(dialect_core).values())
    except Exception:
        values = []
    for value in values:
        if isinstance(value, types.ModuleType) and _has_types(value):
            return value
    named = sys.modules.get("manifest_types")
    if named is not None and _has_types(named):
        return named
    for module in list(sys.modules.values()):
        if isinstance(module, types.ModuleType) and _has_types(module):
            return module
    return None


def _candidate_roots():
    starts = []
    for raw in (
        getattr(dialect_core, "__file__", None),
        __file__,
        os.getcwd(),
    ):
        if raw:
            try:
                starts.append(Path(raw).resolve())
            except OSError:
                pass
    for entry in list(sys.path):
        if entry:
            try:
                starts.append(Path(entry).resolve())
            except OSError:
                pass
    seen = set()
    for start in starts:
        for p in [start] + list(start.parents):
            if p in seen:
                continue
            seen.add(p)
            yield p


def _from_files():
    for p in _candidate_roots():
        bases = []
        if p.name == "gen":
            bases.append(p / "manifest-types")
        bases.append(p / "gen" / "manifest-types")
        for base in bases:
            flat = base / "manifest_types.py"
            pkg = base / "manifest_types" / "__init__.py"
            try:
                if flat.is_file():
                    path = flat
                elif pkg.is_file():
                    path = pkg
                else:
                    continue
            except OSError:
                continue
            existing = sys.modules.get("manifest_types")
            existing_file = getattr(existing, "__file__", None)
            if existing_file:
                try:
                    if Path(existing_file).resolve() == path.resolve():
                        return existing
                except OSError:
                    pass
            previous = sys.modules.get("manifest_types")
            try:
                module = load_module(str(path), "manifest_types")
            except Exception:
                if previous is not None:
                    sys.modules["manifest_types"] = previous
                else:
                    sys.modules.pop("manifest_types", None)
                continue
            if _has_types(module):
                return module
    return None


# Last-resort stand-ins with the documented fields and defaults of
# manifest-types' data documents, used only when the real module cannot
# be located.
@dataclasses.dataclass
class _Check:
    name: Optional[str] = None
    expression: Optional[str] = None
    enforcement: str = "auto"


@dataclasses.dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Optional[str] = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dataclasses.field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dataclasses.field(default_factory=dict)
    renamed_from: Optional[str] = None


@dataclasses.dataclass
class _ForeignKey:
    name: Optional[str] = None
    columns: list = dataclasses.field(default_factory=list)
    ref_unique_id: Optional[str] = None
    referenced_columns: list = dataclasses.field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclasses.dataclass
class _KeyConstraint:
    name: Optional[str] = None
    columns: list = dataclasses.field(default_factory=list)
    enforcement: str = "auto"


@dataclasses.dataclass
class _Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Optional[str] = None
    tags: list = dataclasses.field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = dataclasses.field(default_factory=dict)
    columns: list = dataclasses.field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dataclasses.field(default_factory=list)
    foreign_keys: list = dataclasses.field(default_factory=list)
    checks: list = dataclasses.field(default_factory=list)
    indexes: list = dataclasses.field(default_factory=list)
    physical: dict = dataclasses.field(default_factory=dict)
    grants: list = dataclasses.field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclasses.dataclass
class _Manifest:
    metadata: dict = dataclasses.field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = dataclasses.field(default_factory=dict)
    nodes: dict = dataclasses.field(default_factory=dict)


def _fallback_types():
    return types.SimpleNamespace(
        Node=_Node,
        Column=_Column,
        Manifest=_Manifest,
        KeyConstraint=_KeyConstraint,
        ForeignKey=_ForeignKey,
        Check=_Check,
    )


def _manifest_types():
    found = _from_loaded_modules()
    if found is None:
        found = _from_files()
    if found is None:
        found = _fallback_types()
    return found


def _metadata(mt):
    maker = getattr(mt, "new_metadata", None)
    if callable(maker):
        try:
            return maker()
        except Exception:
            pass
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0a1",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "00000000-0000-0000-0000-000000000000",
    }


def _as_sql(result):
    if isinstance(result, (list, tuple)):
        assert len(result) == 1, "expected exactly one query, got " + repr(result)
        result = result[0]
    assert isinstance(result, str), "expected SQL text, got " + repr(result)
    return result


@pytest.fixture()
def scenario():
    mt = _manifest_types()

    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
    )

    amount = mt.Column(name="amount", type="decimal(18,2)", nullable=False)
    pk = mt.KeyConstraint(name="pk_orders", columns=["id", "line"])
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
    )
    check = mt.Check(name="ck_orders_1", expression="amount >= 0")

    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="line", type="integer", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            amount,
        ],
        primary_key=pk,
        foreign_keys=[fk],
        checks=[check],
    )

    manifest = mt.Manifest(
        metadata=_metadata(mt),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )

    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    if bound is not None:
        dialect = bound

    return {
        "dialect": dialect,
        "orders": orders,
        "pk": pk,
        "fk": fk,
        "check": check,
        "amount": amount,
    }


def _queries(s):
    d = s["dialect"]
    n = s["orders"]
    return {
        "primary_key": _as_sql(d.integrity_query(n, "primary_key", s["pk"])),
        "foreign_key": _as_sql(d.integrity_query(n, "foreign_key", s["fk"])),
        "check": _as_sql(d.integrity_query(n, "check", s["check"])),
        "not_null": _as_sql(d.integrity_query(n, "not_null", s["amount"])),
    }


def test_each_integrity_query_parses_with_sqlglot(scenario):
    queries = _queries(scenario)
    for kind in ("primary_key", "foreign_key", "check", "not_null"):
        parsed = sqlglot.parse_one(queries[kind])
        assert parsed is not None, "query for " + kind + " did not parse"


def test_primary_key_query(scenario):
    q = _queries(scenario)["primary_key"]
    assert "GROUP BY id, line" in q
    assert "HAVING COUNT(*) > 1" in q
    assert "IS NULL" in q


def test_foreign_key_query(scenario):
    q = _queries(scenario)["foreign_key"]
    assert "NOT EXISTS" in q
    assert "core.customer" in q


def test_check_query(scenario):
    q = _queries(scenario)["check"]
    assert q == "SELECT * FROM core.orders WHERE NOT (amount >= 0)"


def test_not_null_query(scenario):
    q = _queries(scenario)["not_null"]
    assert q == "SELECT * FROM core.orders WHERE amount IS NULL"