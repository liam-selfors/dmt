# hotdocs-criterion: sha256:edc79690f0799d6fbce19b5fe25d3e6fde445f9bbc1eb5dda172b738adcb8c40
"""AC-DIFF-010: grants are diffed as (privilege, role) sets against `previous`.

Given a dialect with grants true, desired grants select to [analyst, auditor],
previous grants select to [analyst, intern], and a new entity with grants
select to [analyst]; when diff is called, then the existing entity gives
grant select auditor and revoke select intern, and the new entity gives
create_table and grant select analyst.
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


def _candidate_gen_dirs():
    starts = []
    for f in (getattr(diff_engine, "__file__", None), __file__):
        if f:
            starts.append(Path(f).resolve())
    starts.append(Path(os.getcwd()).resolve() / "_")
    seen = []
    for start in starts:
        for p in start.parents:
            cands = [p] if p.name == "gen" else []
            cands.append(p / "gen")
            for c in cands:
                if c.is_dir() and c not in seen:
                    seen.append(c)
    return seen


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("cannot locate dependency " + slug)


def _dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


EXISTING_ID = "entity.shop.orders"
NEW_ID = "entity.shop.customers"


def _column(mt, meta=None):
    return mt.Column(
        name="id",
        type="bigint",
        nullable=False,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta=dict(meta or {}),
        renamed_from=None,
    )


def _entity(mt, unique_id, name, roles):
    return mt.Node(
        unique_id=unique_id,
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
        columns=[_column(mt)],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[mt.Grant(privilege="select", to=list(roles))],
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
        columns=[_column(mt, {"physical_type": "BIGINT"})],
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


def _manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _pairs(changes, unique_id, kind):
    result = set()
    for c in changes:
        if field(c, "unique_id") == unique_id and field(c, "kind") == kind:
            detail = field(c, "detail")
            result.add((field(detail, "privilege"), field(detail, "role")))
    return result


def _kinds(changes, unique_id):
    return [field(c, "kind") for c in changes if field(c, "unique_id") == unique_id]


def test_grants_diffed_against_previous_and_new_entity_grants():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "grants") is True

    desired = _manifest(
        mt,
        {
            EXISTING_ID: _entity(mt, EXISTING_ID, "orders", ["analyst", "auditor"]),
            NEW_ID: _entity(mt, NEW_ID, "customers", ["analyst"]),
        },
    )
    previous = _manifest(
        mt, {EXISTING_ID: _entity(mt, EXISTING_ID, "orders", ["analyst", "intern"])}
    )
    catalog_node = _catalog_table(mt, "orders")
    catalog = _manifest(mt, {catalog_node.unique_id: catalog_node}, project_name=None)

    modes = {EXISTING_ID: {}, NEW_ID: {}}

    result = diff_engine.diff(desired, catalog, dialect, modes, previous=previous)
    changes = list(field(result, "changes"))

    # Existing entity: grant select auditor, revoke select intern.
    assert _pairs(changes, EXISTING_ID, "grant") == {("select", "auditor")}
    assert _pairs(changes, EXISTING_ID, "revoke") == {("select", "intern")}
    assert "create_table" not in _kinds(changes, EXISTING_ID)

    # New entity: create_table and grant select analyst.
    new_kinds = _kinds(changes, NEW_ID)
    assert "create_table" in new_kinds
    assert _pairs(changes, NEW_ID, "grant") == {("select", "analyst")}
    assert _pairs(changes, NEW_ID, "revoke") == set()