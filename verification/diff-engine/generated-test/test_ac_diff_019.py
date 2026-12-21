# hotdocs-criterion: sha256:cb8f2fef1544ac35da726ad9c494aa61aa504ae77e2f6acb8cb0e9c970951c3a
import copy
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

import diff_engine


ENTITY_ID = "entity.shop.t"
TABLE_ID = "table.core.t"
RELATION = "core.t"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    dirs = []
    try:
        here = Path(diff_engine.__file__).resolve()
    except Exception:
        here = None
    if here is not None:
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def _dependency(slug):
    module_name = slug.replace("-", "_")
    # Prefer the copy the component under test already shares.
    attr = getattr(diff_engine, module_name, None)
    if attr is not None and hasattr(attr, "__file__"):
        return attr
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


@pytest.fixture(scope="module")
def deps():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")
    return mt, dc


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test-ac-diff-019",
    }


def _columns(mt, descriptions=None, catalog=False):
    descriptions = descriptions or {}
    cols = []
    for name in ("a", "b"):
        meta = {"physical_type": "BIGINT"} if catalog else {}
        cols.append(
            mt.Column(
                name=name,
                type="bigint",
                nullable=True,
                default=None,
                identity=False,
                description=descriptions.get(name, ""),
                classification=None,
                tags=[],
                accepted_values=None,
                meta=meta,
                renamed_from=None,
            )
        )
    return cols


def _entity(mt, physical, description="", col_descriptions=None, indexes=None, grants=None):
    return mt.Node(
        unique_id=ENTITY_ID,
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
        columns=_columns(mt, col_descriptions),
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


def _table(mt, indexes=None):
    return mt.Node(
        unique_id=TABLE_ID,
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
        columns=_columns(mt, catalog=True),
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
        metadata=_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="snowflake",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def _dialect(dc):
    class SnowflakeLikeDialect(dc.BaseDialect):
        pass

    d = SnowflakeLikeDialect()
    try:
        d.name = "snowflake"
    except Exception:
        pass
    try:
        d.variant = None
    except Exception:
        pass
    caps = d.capabilities
    if dataclasses.is_dataclass(caps):
        caps = dataclasses.replace(caps, dialect="snowflake", indexes=True, comments=True)
    else:
        caps = copy.deepcopy(caps)
        caps.dialect = "snowflake"
        caps.indexes = True
        caps.comments = True
    d.capabilities = caps
    return d


def _changes_for_t(change_set):
    out = []
    for c in field(change_set, "changes"):
        if field(c, "relation_key") == RELATION or field(c, "unique_id") in (ENTITY_ID, TABLE_ID):
            out.append(c)
    return out


def _run(mt, dc, desired_physical, previous_physical):
    manifest = _manifest(mt, [_entity(mt, copy.deepcopy(desired_physical))])
    catalog = _manifest(mt, [_table(mt)], project_name=None)
    previous = _manifest(mt, [_entity(mt, copy.deepcopy(previous_physical))])
    cs = diff_engine.diff(manifest, catalog, _dialect(dc), {ENTITY_ID: {}}, previous=previous)
    return _changes_for_t(cs)


def test_equivalent_empty_physical_options_produce_no_change(deps):
    mt, dc = deps
    assert _run(mt, dc, {"snowflake": {}}, {}) == []
    assert _run(mt, dc, {}, {"snowflake": {}}) == []
    assert _run(mt, dc, {"snowflake": None}, {"snowflake": {}}) == []


def test_changed_physical_options_rebuild_and_only_grant_besides(deps):
    mt, dc = deps
    desired = _entity(
        mt,
        {"snowflake": {"cluster_by": ["b"]}},
        description="the t table",
        col_descriptions={"a": "column a"},
        indexes=[mt.Index(name="ix_new", columns=["a"], unique=False)],
        grants=[mt.Grant(privilege="select", to=["bi"])],
    )
    catalog_table = _table(mt, indexes=[mt.Index(name="ix_old", columns=["b"], unique=False)])
    previous_entity = _entity(
        mt,
        {"snowflake": {"cluster_by": ["a"]}},
        indexes=[mt.Index(name="ix_old", columns=["b"], unique=False)],
        grants=[],
    )
    manifest = _manifest(mt, [desired])
    catalog = _manifest(mt, [catalog_table], project_name=None)
    previous = _manifest(mt, [previous_entity])

    cs = diff_engine.diff(manifest, catalog, _dialect(dc), {ENTITY_ID: {}}, previous=previous)
    changes = _changes_for_t(cs)
    kinds = sorted(field(c, "kind") for c in changes)
    assert kinds == ["grant", "rebuild_table"], kinds

    rebuild = next(c for c in changes if field(c, "kind") == "rebuild_table")
    assert field(rebuild, "detail")["reason"] == "physical options changed"
    assert field(rebuild, "classification") == "destructive"

    grant = next(c for c in changes if field(c, "kind") == "grant")
    detail = field(grant, "detail")
    assert detail["privilege"] == "select"
    assert detail["role"] == "bi"