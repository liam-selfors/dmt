# hotdocs-criterion: sha256:b82b9af751ec760d3f0213556b3a0c6b3501ccbb52832ed2290cb66bbb296f4e
"""AC-DIFF-010: grants are diffed as (privilege, role) sets against previous.

Given a dialect with grants true, desired grants select to [analyst, auditor],
previous grants select to [analyst, intern], and a new entity with grants
select to [analyst]
When diff is called
Then the existing entity gives grant select auditor and revoke select intern,
and the new entity gives create_table and grant select analyst
"""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    dirs = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    dirs.append(Path.cwd() / "gen")
    for p in Path(__file__).resolve().parents:
        if (p / "gen").is_dir():
            dirs.append(p / "gen")
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def _dependency(slug):
    module_name = slug.replace("-", "_")
    path = None
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path = flat
            break
        if pkg.is_file():
            path = pkg
            break
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None and existing_file:
            return existing
        if existing_file and path is not None and os.path.realpath(
            existing_file
        ) == os.path.realpath(str(path)):
            return existing
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


def _make_dialect(dc):
    base_caps = getattr(dc.BaseDialect, "capabilities", None)
    if not dataclasses.is_dataclass(base_caps):
        base_caps = dc.BaseDialect().capabilities
    caps = dataclasses.replace(base_caps, dialect="duckdb", grants=True)

    class GrantsDialect(dc.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "duckdb"
            self.variant = None
            self.capabilities = caps

    return GrantsDialect()


def test_ac_diff_010_grants_compared_as_sets_against_previous():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    def column():
        return mt.Column(name="id", type="integer")

    def entity(name, roles):
        return mt.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            schema="core",
            columns=[column()],
            grants=[mt.Grant(privilege="select", to=list(roles))],
            original_file_path="models/" + name + ".yml",
        )

    def catalog_table(name):
        return mt.Node(
            unique_id="table.core." + name,
            resource_type="table",
            package=None,
            name=name,
            schema="core",
            columns=[column()],
            original_file_path=None,
        )

    def manifest_of(nodes, project_name="shop"):
        return mt.Manifest(
            metadata=mt.new_metadata(),
            project_name=project_name,
            target_name="dev",
            adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={n.unique_id: n for n in nodes},
        )

    orders = entity("orders", ["analyst", "auditor"])
    customers = entity("customers", ["analyst"])
    manifest = manifest_of([orders, customers])
    catalog = manifest_of([catalog_table("orders")], project_name=None)
    previous = manifest_of([entity("orders", ["analyst", "intern"])])
    modes = {"entity.shop.orders": {}, "entity.shop.customers": {}}

    dialect = _make_dialect(dc)
    assert dialect.capabilities.grants is True

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)
    changes = list(field(result, "changes"))

    def project(c):
        detail = field(c, "detail") or {}
        kind = field(c, "kind")
        if kind in ("grant", "revoke"):
            extra = (detail.get("privilege"), detail.get("role"))
        else:
            extra = (None, None)
        return (
            kind,
            field(c, "unique_id"),
            field(c, "relation_key"),
            field(c, "classification"),
            field(c, "column"),
            field(c, "constraint"),
        ) + extra

    actual = [project(c) for c in changes]
    expected = [
        ("create_table", "entity.shop.customers", "core.customers", "additive",
         None, None, None, None),
        ("grant", "entity.shop.customers", "core.customers", "safe",
         None, None, "select", "analyst"),
        ("grant", "entity.shop.orders", "core.orders", "safe",
         None, None, "select", "auditor"),
        ("revoke", "entity.shop.orders", "core.orders", "safe",
         None, None, "select", "intern"),
    ]
    assert actual == expected

    for c in changes:
        if field(c, "kind") in ("grant", "revoke"):
            assert field(c, "detail") == {
                "privilege": "select",
                "role": project(c)[7],
            }
        else:
            assert field(c, "detail") == {}