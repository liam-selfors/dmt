# hotdocs-criterion: sha256:986719b34002d69d508afa9d6cb0b22bd46863808b790fc29c6c638fe9b25fe1
"""AC-DIFF-017 (covers R-DIFF-013): check changes carry the check's expression."""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


_CACHE = {}


def _dep(slug, required_attr):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        _CACHE[slug] = existing
        return existing
    path = _dep_path(slug)
    assert path is not None, "cannot locate dependency " + slug
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            _CACHE[slug] = existing
            return existing
    module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


def mt():
    return _dep("manifest-types", "Manifest")


def dc():
    return _dep("dialect-core", "BaseDialect")


UID = "entity.shop.t"


def _base_capabilities():
    caps = getattr(dc().BaseDialect, "capabilities", None)
    if caps is None or not dataclasses.is_dataclass(caps):
        caps = dc().BaseDialect().capabilities
    return caps


def make_dialect(constraint_names):
    caps = dataclasses.replace(
        _base_capabilities(), dialect="duckdb", constraint_names=constraint_names
    )
    base = dc().BaseDialect

    class FakeDuckdb(base):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "duckdb"
            self.variant = None
            self.capabilities = caps

    FakeDuckdb.capabilities = caps
    return FakeDuckdb()


def columns():
    m = mt()
    return [
        m.Column(name="id", type="integer", nullable=False),
        m.Column(name="hours", type="integer"),
    ]


def entity(checks, with_pk=True):
    m = mt()
    return m.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=columns(),
        primary_key=m.KeyConstraint(name="pk_t", columns=["id"]) if with_pk else None,
        checks=[m.Check(name=n, expression=e) for n, e in checks],
        original_file_path="models/t.yml",
    )


def catalog_table(pk_name, checks):
    m = mt()
    return m.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=columns(),
        primary_key=m.KeyConstraint(name=pk_name, columns=["id"]) if pk_name else None,
        checks=[m.Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )


def manifest(node):
    m = mt()
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def catalog(node):
    m = mt()
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def modes_for(node):
    names = []
    if node.primary_key is not None:
        names.append(node.primary_key.name)
    names.extend(c.name for c in node.checks)
    return {node.unique_id: {n: "native" for n in names}}


def test_constraint_names_false_check_add_and_drop_carry_expressions():
    desired = entity([("ck_t_hours", "hours > 0 and hours <= 20")])
    m = manifest(desired)
    cat = catalog(
        catalog_table("t_pkey", [("t_hours_check", "((hours > 0) AND (hours <= 24))")])
    )
    result = diff_engine.diff(
        m, cat, make_dialect(False), modes_for(desired), previous=m
    )
    changes = list(field(result, "changes"))
    check_changes = [c for c in changes if field(c, "constraint_kind") == "check"]
    assert [field(c, "kind") for c in check_changes] == ["drop_constraint", "add_constraint"]

    drop, add = check_changes
    assert field(add, "constraint") == "ck_t_hours"
    assert field(add, "relation_key") == "core.t"
    assert field(add, "detail") == {"mode": "native", "expression": "hours > 0 and hours <= 20"}
    assert field(add, "message") == "add check ck_t_hours on core.t: hours > 0 and hours <= 20"

    assert field(drop, "constraint") == "t_hours_check"
    assert field(drop, "relation_key") == "core.t"
    assert field(drop, "detail") == {
        "name": "t_hours_check",
        "expression": "((hours > 0) AND (hours <= 24))",
    }
    assert (
        field(drop, "message")
        == "drop check t_hours_check on core.t: ((hours > 0) AND (hours <= 24))"
    )


def test_constraint_names_true_changed_check_drop_then_add():
    desired = entity([("ck_t_hours", "hours <= 20")])
    m = manifest(desired)
    prev = manifest(entity([("ck_t_hours", "hours <= 24")]))
    cat = catalog(catalog_table("pk_t", [("ck_t_hours", "(hours <= 24)")]))
    result = diff_engine.diff(
        m, cat, make_dialect(True), modes_for(desired), previous=prev
    )
    changes = list(field(result, "changes"))
    assert [field(c, "kind") for c in changes] == ["drop_constraint", "add_constraint"]
    drop, add = changes
    assert field(drop, "constraint") == "ck_t_hours"
    assert field(drop, "constraint_kind") == "check"
    assert field(drop, "message") == "drop check ck_t_hours on core.t: (hours <= 24)"
    assert field(add, "constraint") == "ck_t_hours"
    assert field(add, "constraint_kind") == "check"
    assert field(add, "message") == "add check ck_t_hours on core.t: hours <= 20"


def test_primary_key_add_message_has_no_expression():
    desired = entity([])
    m = manifest(desired)
    cat = catalog(catalog_table(None, []))
    result = diff_engine.diff(
        m, cat, make_dialect(True), modes_for(desired), previous=m
    )
    changes = list(field(result, "changes"))
    matching = [
        c
        for c in changes
        if field(c, "kind") == "add_constraint" and field(c, "constraint") == "pk_t"
    ]
    assert len(matching) == 1
    change = matching[0]
    assert field(change, "constraint_kind") == "primary_key"
    assert field(change, "message") == "add primary_key pk_t on core.t"
    assert field(change, "detail") == {"mode": "native"}