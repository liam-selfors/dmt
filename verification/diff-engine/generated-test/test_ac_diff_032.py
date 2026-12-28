# hotdocs-criterion: sha256:55e7eca8995c34b76ab02c270e3af55fc678d2d7d6b5f69449eb0c25c61d6cb1
import importlib.util
import sys
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_bases(slug):
    bases = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            bases.append(p / slug)
        bases.append(p / "gen" / slug)
    cwd = Path.cwd().resolve()
    for p in [cwd] + list(cwd.parents):
        bases.append(p / "gen" / slug)
    return bases


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _CACHE[slug] = existing
        return existing
    for base in _candidate_bases(slug):
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            f = getattr(existing, "__file__", None)
            if f and Path(f).resolve() == path.resolve():
                _CACHE[slug] = existing
                return existing
        mod = load_module(str(path), module_name)
        _CACHE[slug] = mod
        return mod
    raise RuntimeError("dependency not found: " + slug)


def mt():
    return _dep("manifest-types")


def dc():
    return _dep("dialect-core")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UID = "entity.shop.orders"
CK = "ck_orders_status_values"
WARNING = (
    "core.orders.status has the enum type core.order_status; the plan keeps it only "
    "while the model has type string and accepted_values with exactly its labels "
    "(new, paid). To keep the enum, change its labels in the database or the list "
    "in the model"
)


def _manifest(status_type, accepted_values):
    m = mt()
    node = m.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=[
            m.Column(name="id", type="integer"),
            m.Column(name="status", type=status_type, accepted_values=accepted_values),
        ],
        original_file_path="models/orders.yml",
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def _catalog(checks=None):
    m = mt()
    node = m.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=[
            m.Column(name="id", type="integer"),
            m.Column(
                name="status",
                type="string",
                accepted_values=["new", "paid"],
                meta={"physical_type": "CORE.ORDER_STATUS", "enum_type": "core.order_status"},
            ),
        ],
        checks=list(checks or []),
        original_file_path=None,
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.orders": node},
    )


def _modes(accepted_values):
    return {UID: ({CK: "native"} if accepted_values is not None else {})}


def _run(status_type, accepted_values, catalog_checks=None):
    return diff_engine.diff(
        _manifest(status_type, accepted_values),
        _catalog(catalog_checks),
        dc().BaseDialect(),
        _modes(accepted_values),
        previous=None,
    )


def _assert_alter(change, to_type):
    assert field(change, "kind") == "alter_column_type"
    assert field(change, "unique_id") == UID
    assert field(change, "relation_key") == "core.orders"
    assert field(change, "column") == "status"
    assert field(change, "classification") == "destructive"
    assert dict(field(change, "detail")) == {
        "from_type": "CORE.ORDER_STATUS",
        "to_type": to_type,
        "change": "incompatible",
    }


def _alters(cs):
    return [c for c in field(cs, "changes") if field(c, "kind") == "alter_column_type"]


def test_matching_labels_any_order_no_changes():
    cs = _run("string", ["paid", "new"])
    assert list(field(cs, "changes")) == []
    assert list(field(cs, "warnings")) == []


def test_extra_label_alters_type_and_adds_check():
    cs = _run("string", ["new", "paid", "refunded"])
    changes = list(field(cs, "changes"))
    assert len(changes) == 2
    _assert_alter(changes[0], "VARCHAR")
    add = changes[1]
    assert field(add, "kind") == "add_constraint"
    assert field(add, "constraint") == CK
    assert field(add, "relation_key") == "core.orders"
    assert list(field(cs, "warnings")) == [WARNING]


def test_case_differs_alters_type():
    cs = _run("string", ["New", "paid"])
    alters = _alters(cs)
    assert len(alters) == 1
    _assert_alter(alters[0], "VARCHAR")
    assert list(field(cs, "warnings")) == [WARNING]


def test_no_accepted_values_alters_type_without_add_constraint():
    cs = _run("string", None)
    changes = list(field(cs, "changes"))
    assert len(changes) == 1
    _assert_alter(changes[0], "VARCHAR")
    assert not any(field(c, "kind") == "add_constraint" for c in changes)
    assert list(field(cs, "warnings")) == [WARNING]


def test_bounded_string_alters_type():
    cs = _run("string(20)", ["new", "paid"])
    alters = _alters(cs)
    assert len(alters) == 1
    _assert_alter(alters[0], "VARCHAR(20)")
    assert list(field(cs, "warnings")) == [WARNING]


def test_matching_labels_with_matching_catalog_check_no_changes():
    check = mt().Check(name=CK, expression="status IN ('new', 'paid')", enforcement="auto")
    cs = _run("string", ["new", "paid"], [check])
    assert list(field(cs, "changes")) == []
    assert list(field(cs, "warnings")) == []