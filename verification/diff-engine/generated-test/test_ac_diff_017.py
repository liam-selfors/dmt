# hotdocs-criterion: sha256:aaa19738a240115388ec7518a2d388a800d88cb0eec085d259678b4efaa13238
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


def _module_path(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _find_dependency_path(slug):
    module_name = slug.replace("-", "_")
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            candidates = []
            if p.name == "gen":
                candidates.append(p / slug)
            candidates.append(p / "gen" / slug)
            for base in candidates:
                if base.is_dir():
                    found = _module_path(base, module_name)
                    if found is not None:
                        return found
    raise RuntimeError("cannot locate dependency " + slug)


_CACHE = {}


def _dependency(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    path = _find_dependency_path(slug)
    existing = sys.modules.get(module_name)
    module = None
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            module = existing
    if module is None:
        module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


def mt():
    return _dependency("manifest-types")


def dc():
    return _dependency("dialect-core")


def make_dialect(constraint_names):
    d = dc().BaseDialect(quoting=False)
    caps = d.capabilities
    if dataclasses.is_dataclass(caps) and not isinstance(caps, type):
        caps = dataclasses.replace(caps, constraint_names=constraint_names)
    elif isinstance(caps, dict):
        caps = dict(caps)
        caps["constraint_names"] = constraint_names
    else:
        setattr(caps, "constraint_names", constraint_names)
    d.capabilities = caps
    return d


def columns():
    m = mt()
    return [
        m.Column(name="id", type="integer", nullable=False),
        m.Column(name="hours", type="integer", nullable=True),
    ]


def catalog_columns():
    m = mt()
    return [
        m.Column(name="id", type="integer", nullable=False, meta={"physical_type": "INTEGER"}),
        m.Column(name="hours", type="integer", nullable=True, meta={"physical_type": "INTEGER"}),
    ]


def entity_manifest(check_expression=None, with_check=True):
    m = mt()
    checks = []
    if with_check:
        checks = [m.Check(name="ck_t_hours", expression=check_expression, enforcement="native")]
    node = m.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=columns(),
        primary_key=m.KeyConstraint(name="pk_t", columns=["id"], enforcement="native"),
        checks=checks,
        original_file_path="models/t.yml",
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


def catalog_manifest(pk_name, checks):
    m = mt()
    pk = None
    if pk_name is not None:
        pk = m.KeyConstraint(name=pk_name, columns=["id"])
    node = m.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=catalog_columns(),
        primary_key=pk,
        checks=[m.Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def modes(with_check=True):
    m = {"pk_t": "native"}
    if with_check:
        m["ck_t_hours"] = "native"
    return {"entity.shop.t": m}


def changes_of(result):
    return list(field(result, "changes"))


def test_check_changes_carry_expression_with_platform_names():
    manifest = entity_manifest("hours > 0 and hours <= 20")
    previous = entity_manifest("hours > 0 and hours <= 20")
    catalog = catalog_manifest("t_pkey", [("t_hours_check", "((hours > 0) AND (hours <= 24))")])
    result = diff_engine.diff(manifest, catalog, make_dialect(False), modes(), previous=previous)
    changes = changes_of(result)
    check_changes = [
        c for c in changes
        if field(c, "kind") in ("add_constraint", "drop_constraint")
        and field(c, "constraint_kind") == "check"
    ]
    assert len(check_changes) == 2, [field(c, "message") for c in changes]
    adds = [c for c in check_changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in check_changes if field(c, "kind") == "drop_constraint"]
    assert len(adds) == 1 and len(drops) == 1
    add = adds[0]
    drop = drops[0]
    assert field(add, "constraint") == "ck_t_hours"
    assert field(add, "detail") == {"mode": "native", "expression": "hours > 0 and hours <= 20"}
    assert field(add, "message") == "add check ck_t_hours on core.t: hours > 0 and hours <= 20"
    assert field(drop, "detail") == {"name": "t_hours_check", "expression": "((hours > 0) AND (hours <= 24))"}
    assert field(drop, "message") == "drop check t_hours_check on core.t: ((hours > 0) AND (hours <= 24))"


def test_changed_check_with_kept_names_drops_then_adds():
    manifest = entity_manifest("hours <= 20")
    previous = entity_manifest("hours <= 24")
    catalog = catalog_manifest("pk_t", [("ck_t_hours", "(hours <= 24)")])
    result = diff_engine.diff(manifest, catalog, make_dialect(True), modes(), previous=previous)
    changes = changes_of(result)
    assert [field(c, "kind") for c in changes] == ["drop_constraint", "add_constraint"], [
        field(c, "message") for c in changes
    ]
    assert field(changes[0], "message") == "drop check ck_t_hours on core.t: (hours <= 24)"
    assert field(changes[1], "message") == "add check ck_t_hours on core.t: hours <= 20"


def test_primary_key_add_message_has_no_expression():
    manifest = entity_manifest(with_check=False)
    previous = entity_manifest(with_check=False)
    catalog = catalog_manifest(None, [])
    result = diff_engine.diff(manifest, catalog, make_dialect(True), modes(False), previous=previous)
    changes = changes_of(result)
    pk_adds = [
        c for c in changes
        if field(c, "kind") == "add_constraint" and field(c, "constraint") == "pk_t"
    ]
    assert len(pk_adds) == 1, [field(c, "message") for c in changes]
    assert field(pk_adds[0], "message") == "add primary_key pk_t on core.t"
    assert field(pk_adds[0], "detail") == {"mode": "native"}