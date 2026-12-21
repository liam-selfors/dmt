# hotdocs-criterion: sha256:8eaad3426d39905fa0ece311f802f8e8c6b16aae151087dbac81bfe943e71351
"""AC-DIFF-010: grants are diffed as (privilege, role) sets against previous.

Given a dialect with grants true, desired grants select to [analyst, auditor],
previous grants select to [analyst, intern], and a new entity with grants
select to [analyst]
When diff is called
Then the existing entity gives grant select auditor and revoke select intern,
and the new entity gives create_table and grant select analyst
"""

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


def _gen_dir():
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _entity(mt, name, grants):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(
                name="id",
                type="bigint",
                nullable=True,
                default=None,
                identity=False,
                description="",
                classification=None,
                tags=[],
                accepted_values=None,
                meta={},
                renamed_from=None,
            )
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[mt.Grant(privilege=p, to=list(roles)) for p, roles in grants],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _catalog_table(mt, name):
    return mt.Node(
        unique_id="table.core." + name,
        resource_type="table",
        package=None,
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(
                name="id",
                type="bigint",
                nullable=True,
                default=None,
                identity=False,
                description="",
                classification=None,
                tags=[],
                accepted_values=None,
                meta={"physical_type": "BIGINT"},
                renamed_from=None,
            )
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def test_ac_diff_010_grants_diffed_as_sets_against_previous():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "grants") is True

    existing_desired = _entity(mt, "orders", [("select", ["analyst", "auditor"])])
    new_desired = _entity(mt, "customers", [("select", ["analyst"])])
    existing_previous = _entity(mt, "orders", [("select", ["analyst", "intern"])])

    manifest = _manifest(mt, "shop", [existing_desired, new_desired])
    previous = _manifest(mt, "shop", [existing_previous])
    catalog = _manifest(mt, None, [_catalog_table(mt, "orders")])

    modes = {"entity.shop.orders": {}, "entity.shop.customers": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)
    changes = list(field(result, "changes"))

    def by_uid(uid):
        return [c for c in changes if field(c, "unique_id") == uid]

    def grant_pairs(cs):
        out = set()
        for c in cs:
            kind = field(c, "kind")
            if kind in ("grant", "revoke"):
                detail = field(c, "detail")
                out.add(
                    (kind, field(detail, "privilege"), field(detail, "role"))
                )
        return out

    existing_changes = by_uid("entity.shop.orders")
    assert grant_pairs(existing_changes) == {
        ("grant", "select", "auditor"),
        ("revoke", "select", "intern"),
    }
    assert "create_table" not in [field(c, "kind") for c in existing_changes]

    new_changes = by_uid("entity.shop.customers")
    new_kinds = [field(c, "kind") for c in new_changes]
    assert "create_table" in new_kinds
    assert grant_pairs(new_changes) == {("grant", "select", "analyst")}

    for c in changes:
        if field(c, "kind") in ("grant", "revoke"):
            assert field(c, "classification") == "safe"