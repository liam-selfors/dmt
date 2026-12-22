# hotdocs-criterion: sha256:0469f65b975663b7d94a0d90ff41fd1017a030667502636d9af38a9a0fc9239d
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


def _candidate_paths(slug):
    name = slug.replace("-", "_")
    roots = []
    for start in (Path(diff_engine.__file__).resolve(), Path(os.getcwd()).resolve()):
        for p in [start] + list(start.parents):
            if p.name == "gen":
                roots.append(p)
            else:
                roots.append(p / "gen")
    seen = set()
    for r in roots:
        if r in seen:
            continue
        seen.add(r)
        base = r / slug
        flat = base / (name + ".py")
        if flat.is_file():
            yield flat
        pkg = base / name / "__init__.py"
        if pkg.is_file():
            yield pkg


_DEPS = {}


def _load_dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    name = slug.replace("-", "_")
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        _DEPS[slug] = existing
        return existing
    path = next(_candidate_paths(slug), None)
    assert path is not None, "cannot locate dependency " + slug
    mod = load_module(str(path), name)
    _DEPS[slug] = mod
    return mod


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_dialect():
    dialect_core = _load_dep("dialect-core")

    class SnowflakeLikeDialect(dialect_core.BaseDialect):
        name = "snowflake"
        variant = None

    d = SnowflakeLikeDialect()
    caps = d.capabilities
    assert field(caps, "indexes") is True
    assert field(caps, "comments") is True
    assert d.name == "snowflake"
    return d


def column(name, typ, description="", meta=None):
    return {
        "name": name,
        "type": typ,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta if meta is not None else {},
        "renamed_from": None,
    }


def node(unique_id, resource_type, package, columns, *, description="",
         indexes=None, physical=None, grants=None, original_file_path=None):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": indexes if indexes is not None else [],
        "physical": physical if physical is not None else {},
        "grants": grants if grants is not None else [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def manifest(nodes, project_name="shop"):
    manifest_types = _load_dep("manifest-types")
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "snowflake",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    })


UID = "entity.shop.t"


def entity(physical, *, description="", col_b_description="", indexes=None, grants=None):
    return node(
        UID, "entity", "shop",
        [column("a", "bigint"), column("b", "bigint", description=col_b_description)],
        description=description,
        indexes=indexes,
        physical=physical,
        grants=grants,
        original_file_path="models/t.yml",
    )


def catalog(indexes=None):
    return manifest([
        node(
            "table.core.t", "table", None,
            [column("a", "bigint", meta={"physical_type": "BIGINT"}),
             column("b", "bigint", meta={"physical_type": "BIGINT"})],
            indexes=indexes,
        )
    ], project_name=None)


def changes_for_t(change_set):
    out = []
    for c in field(change_set, "changes"):
        if field(c, "relation_key") == "core.t" or field(c, "unique_id") == UID:
            out.append(c)
    return out


def test_equivalent_empty_physical_options_produce_no_change():
    dialect = make_dialect()
    modes = {UID: {}}
    cases = [
        ({"snowflake": {}}, {}),
        ({}, {"snowflake": {}}),
        ({"snowflake": None}, {"snowflake": {}}),
    ]
    for desired_physical, previous_physical in cases:
        desired = manifest([entity(desired_physical)])
        previous = manifest([entity(previous_physical)])
        result = diff_engine.diff(desired, catalog(), dialect, modes, previous=previous)
        assert changes_for_t(result) == [], (desired_physical, previous_physical)


def test_changed_physical_options_rebuild_with_only_grant_besides():
    dialect = make_dialect()
    modes = {UID: {}}
    desired = manifest([
        entity(
            {"snowflake": {"cluster_by": ["b"]}},
            description="the t table",
            col_b_description="column b",
            indexes=[{"name": "ix_new", "columns": ["b"], "unique": False}],
            grants=[{"privilege": "select", "to": ["bi"]}],
        )
    ])
    previous = manifest([entity({"snowflake": {"cluster_by": ["a"]}})])
    cat = catalog(indexes=[{"name": "ix_old", "columns": ["a"], "unique": False}])

    result = diff_engine.diff(desired, cat, dialect, modes, previous=previous)
    changes = changes_for_t(result)
    kinds = sorted(field(c, "kind") for c in changes)
    assert kinds == ["grant", "rebuild_table"], kinds

    rebuild = next(c for c in changes if field(c, "kind") == "rebuild_table")
    assert field(field(rebuild, "detail"), "reason") == "physical options changed"