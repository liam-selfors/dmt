# hotdocs-criterion: sha256:c6b0fa27f9e3836d19419643ea70580621ee727da319d705fd041d327c1ba0f5
"""AC-DIFF-019: physical option changes rebuild the table (R-DIFF-011)."""

import copy
import importlib.util
import os
import sys
import types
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


def _module_path(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve() / "_")
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _from_diff_engine(module_name, required_attr):
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType):
            f = getattr(value, "__file__", None) or ""
            stem = Path(f).stem if f else ""
            parent = Path(f).parent.name if f else ""
            if (stem == module_name or (stem == "__init__" and parent == module_name)) and hasattr(value, required_attr):
                return value
    return None


def _dependency(slug, required_attr):
    module_name = slug.replace("-", "_")
    found = _from_diff_engine(module_name, required_attr)
    if found is not None:
        return found
    for gen in _candidate_gen_dirs():
        path = _module_path(gen / slug, module_name)
        if path is None:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    raise RuntimeError("cannot locate dependency " + slug)


_DEPS = {}


def deps():
    if not _DEPS:
        _DEPS["mt"] = _dependency("manifest-types", "Manifest")
        _DEPS["dc"] = _dependency("dialect-core", "BaseDialect")
    return _DEPS["mt"], _DEPS["dc"]


UID = "entity.p.t"
CAT_UID = "table.core.t"


def make_dialect():
    _, dc = deps()

    class SnowflakeDialect(dc.BaseDialect):
        name = "snowflake"
        variant = None

        def validate_physical(self, options):
            return []

    d = SnowflakeDialect()
    for attr, val in (("name", "snowflake"), ("variant", None)):
        try:
            setattr(d, attr, val)
        except Exception:
            pass
    caps = copy.deepcopy(d.capabilities)
    caps.dialect = "snowflake"
    caps.indexes = True
    caps.comments = True
    try:
        d.capabilities = caps
    except Exception:
        d.capabilities.indexes = True
        d.capabilities.comments = True
    return d


def entity_columns(col_a_description=""):
    mt, _ = deps()
    return [
        mt.Column(name="a", type="integer", description=col_a_description),
        mt.Column(name="b", type="integer"),
    ]


def catalog_columns():
    mt, _ = deps()
    return [
        mt.Column(name="a", type="integer", meta={"physical_type": "INTEGER"}),
        mt.Column(name="b", type="integer", meta={"physical_type": "INTEGER"}),
    ]


def entity_node(physical, description="", col_a_description="", indexes=None, grants=None):
    mt, _ = deps()
    return mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="p",
        name="t",
        schema="core",
        description=description,
        columns=entity_columns(col_a_description),
        indexes=list(indexes or []),
        physical=physical,
        grants=list(grants or []),
        original_file_path="models/t.yml",
    )


def catalog_node(indexes=None):
    mt, _ = deps()
    return mt.Node(
        unique_id=CAT_UID,
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=catalog_columns(),
        indexes=list(indexes or []),
        physical={},
        original_file_path=None,
    )


def manifest(node, project_name="p"):
    mt, _ = deps()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="snowflake",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(node, "unique_id"): node},
    )


def changes_for_t(change_set):
    out = []
    for c in field(change_set, "changes"):
        if field(c, "unique_id") in (UID, CAT_UID) or field(c, "relation_key") == "core.t":
            out.append(c)
    return out


MODES = {UID: {}}


def test_equivalent_empty_physical_options_produce_no_change():
    cases = [
        ({"snowflake": {}}, {}),
        ({}, {"snowflake": {}}),
        ({"snowflake": None}, {"snowflake": {}}),
    ]
    for desired_physical, previous_physical in cases:
        desired = manifest(entity_node(desired_physical))
        previous = manifest(entity_node(previous_physical))
        catalog = manifest(catalog_node(), project_name=None)
        result = diff_engine.diff(desired, catalog, make_dialect(), MODES, previous=previous)
        found = changes_for_t(result)
        assert found == [], (desired_physical, previous_physical, found)


def test_changed_physical_options_rebuild_and_only_grant_besides():
    mt, _ = deps()
    desired_node = entity_node(
        {"snowflake": {"cluster_by": ["b"]}},
        description="the t table",
        col_a_description="column a",
        indexes=[mt.Index(name="ix_new", columns=["a"])],
        grants=[mt.Grant(privilege="select", to=["bi"])],
    )
    previous_node = entity_node({"snowflake": {"cluster_by": ["a"]}})
    catalog = manifest(
        catalog_node(indexes=[mt.Index(name="ix_old", columns=["b"])]),
        project_name=None,
    )
    result = diff_engine.diff(
        manifest(desired_node), catalog, make_dialect(), MODES, previous=manifest(previous_node)
    )
    found = changes_for_t(result)
    kinds = sorted(field(c, "kind") for c in found)
    assert kinds == ["grant", "rebuild_table"], kinds

    rebuild = next(c for c in found if field(c, "kind") == "rebuild_table")
    assert field(rebuild, "detail")["reason"] == "physical options changed"
    assert field(rebuild, "classification") == "destructive"

    grant = next(c for c in found if field(c, "kind") == "grant")
    detail = field(grant, "detail")
    assert detail["privilege"] == "select"
    assert detail["role"] == "bi"