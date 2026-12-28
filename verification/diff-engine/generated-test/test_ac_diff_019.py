# hotdocs-criterion: sha256:8aa86e94ec69bd32472a5bed146dbe493154ea811e9b10ba6bbc9516f7b4b876
"""AC-DIFF-019: physical option changes produce a rebuild_table (R-DIFF-011)."""

import dataclasses
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


REQUIRED_ATTRS = {
    "manifest-types": ("Manifest", "Node", "Column", "Index", "Grant", "new_metadata"),
    "dialect-core": ("BaseDialect", "Capabilities"),
}


def _has_attrs(module, attrs):
    try:
        return all(hasattr(module, a) for a in attrs)
    except Exception:
        return False


def _module_from_loaded(slug):
    module_name = slug.replace("-", "_")
    attrs = REQUIRED_ATTRS[slug]
    existing = sys.modules.get(module_name)
    if existing is not None and _has_attrs(existing, attrs):
        return existing
    # Modules diff_engine (or its submodules) hold references to.
    holders = [diff_engine]
    for name, mod in list(sys.modules.items()):
        if mod is not None and (name == "diff_engine" or name.startswith("diff_engine.")):
            holders.append(mod)
    for holder in holders:
        try:
            values = list(vars(holder).values())
        except Exception:
            continue
        for value in values:
            if isinstance(value, types.ModuleType):
                base = value.__name__.rsplit(".", 1)[-1]
                if (base == module_name or module_name in value.__name__) and _has_attrs(value, attrs):
                    return value
    for name, mod in list(sys.modules.items()):
        if mod is None or not isinstance(mod, types.ModuleType):
            continue
        if (name == module_name or name.endswith("." + module_name) or module_name in name) and _has_attrs(mod, attrs):
            return mod
    return None


def _roots():
    roots = []
    for anchor in (getattr(diff_engine, "__file__", None), __file__, os.getcwd()):
        if not anchor:
            continue
        try:
            p = Path(anchor).resolve()
        except Exception:
            continue
        roots.append(p)
        roots.extend(p.parents)
    for entry in sys.path:
        try:
            p = Path(entry or os.getcwd()).resolve()
        except Exception:
            continue
        roots.append(p)
        roots.extend(p.parents)
    out = []
    for r in roots:
        if r not in out:
            out.append(r)
    return out


def _gen_dirs():
    gens = []
    for r in _roots():
        if r.name == "gen" and r.is_dir():
            gens.append(r)
        try:
            if (r / "gen").is_dir():
                gens.append(r / "gen")
        except Exception:
            pass
    out = []
    for g in gens:
        if g not in out:
            out.append(g)
    return out


def _module_from_files(slug):
    module_name = slug.replace("-", "_")
    slugs = [slug, "comp-" + slug, module_name]
    gens = _gen_dirs()
    for gen in gens:
        for s in slugs:
            base = gen / s
            for path in (base / (module_name + ".py"), base / module_name / "__init__.py"):
                if path.is_file():
                    return load_module(str(path), module_name)
    for gen in gens:
        try:
            for path in gen.glob("*/" + module_name + ".py"):
                if path.is_file():
                    return load_module(str(path), module_name)
            for path in gen.glob("*/" + module_name + "/__init__.py"):
                if path.is_file():
                    return load_module(str(path), module_name)
        except Exception:
            continue
    return None


def _dependency(slug):
    module = _module_from_loaded(slug)
    if module is not None:
        return module
    module = _module_from_files(slug)
    if module is not None:
        return module
    raise RuntimeError("cannot locate dependency " + slug)


@pytest.fixture(scope="module")
def deps():
    manifest_types = _dependency("manifest-types")
    dialect_core = _dependency("dialect-core")
    base_caps = dialect_core.BaseDialect.capabilities
    if not dataclasses.is_dataclass(base_caps):
        base_caps = dialect_core.BaseDialect().capabilities
    caps = dataclasses.replace(
        base_caps, dialect="snowflake", indexes=True, comments=True
    )

    class SnowflakeDialect(dialect_core.BaseDialect):
        name = "snowflake"
        variant = None
        capabilities = caps

    return manifest_types, SnowflakeDialect


def _column(mt, name, description=""):
    return mt.Column(
        name=name,
        type="integer",
        nullable=True,
        default=None,
        identity=False,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _entity(mt, physical, *, description="", col_description="", indexes=None, grants=None):
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description=description,
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[_column(mt, "a", col_description), _column(mt, "b")],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=list(indexes or []),
        physical=physical,
        grants=list(grants or []),
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def _catalog_table(mt, indexes=None):
    return mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[_column(mt, "a"), _column(mt, "b")],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=list(indexes or []),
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
        adapter_type="snowflake",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def _diff(deps, desired_node, previous_node, catalog_indexes=None):
    mt, dialect_cls = deps
    manifest = _manifest(mt, [desired_node])
    catalog = _manifest(mt, [_catalog_table(mt, catalog_indexes)], project_name=None)
    previous = _manifest(mt, [previous_node])
    return diff_engine.diff(
        manifest, catalog, dialect_cls(), {"entity.shop.t": {}}, previous=previous
    )


def test_equivalent_empty_physical_options_have_no_change(deps):
    mt, _ = deps
    cases = [
        ({"snowflake": {}}, {}),
        ({}, {"snowflake": {}}),
        ({"snowflake": None}, {"snowflake": {}}),
    ]
    for desired_physical, previous_physical in cases:
        result = _diff(deps, _entity(mt, desired_physical), _entity(mt, previous_physical))
        changes = list(field(result, "changes"))
        assert changes == [], (desired_physical, previous_physical, changes)


def test_changed_physical_options_rebuild_and_grant_only(deps):
    mt, _ = deps
    desired = _entity(
        mt,
        {"snowflake": {"cluster_by": ["b"]}},
        description="table description",
        col_description="column description",
        indexes=[mt.Index(name="ix_new", columns=["a"], unique=False)],
        grants=[mt.Grant(privilege="select", to=["bi"])],
    )
    previous = _entity(mt, {"snowflake": {"cluster_by": ["a"]}})
    result = _diff(
        deps,
        desired,
        previous,
        catalog_indexes=[mt.Index(name="ix_old", columns=["b"], unique=False)],
    )
    changes = [c for c in field(result, "changes") if field(c, "relation_key") == "core.t"]
    kinds = [field(c, "kind") for c in changes]
    assert kinds == ["rebuild_table", "grant"], kinds

    rebuild, grant = changes
    assert field(rebuild, "unique_id") == "entity.shop.t"
    assert field(rebuild, "classification") == "destructive"
    assert field(field(rebuild, "detail"), "reason") == "physical options changed"

    assert field(grant, "unique_id") == "entity.shop.t"
    assert field(grant, "classification") == "safe"
    grant_detail = field(grant, "detail")
    assert field(grant_detail, "privilege") == "select"
    assert field(grant_detail, "role") == "bi"

    all_changes = list(field(result, "changes"))
    assert len(all_changes) == 2, [field(c, "kind") for c in all_changes]