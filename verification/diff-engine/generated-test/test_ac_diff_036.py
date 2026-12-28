# hotdocs-criterion: sha256:2bbe747df2c9e1a34e91e7897eb468990936ab47648ac374f9405a08fe219dc4
import importlib.util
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
    module_name = slug.replace("-", "_")
    paths = []
    try:
        here = Path(diff_engine.__file__).resolve()
    except Exception:
        return paths
    for parent in here.parents:
        if parent.name == "gen":
            base = parent / slug
            paths.append(base / (module_name + ".py"))
            paths.append(base / module_name / "__init__.py")
            break
    # also the sibling-of-component layout
    base = here.parent.parent / slug
    paths.append(base / (module_name + ".py"))
    paths.append(base / module_name / "__init__.py")
    return paths


_CACHE = {}


def _dep(slug, attr):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, attr):
        _CACHE[slug] = existing
        return existing
    for path in _candidate_paths(slug):
        if path.is_file():
            mod = load_module(str(path), module_name)
            _CACHE[slug] = mod
            return mod
    raise RuntimeError("cannot locate dependency " + slug)


def mt():
    return _dep("manifest-types", "Manifest")


def dc():
    return _dep("dialect-core", "BaseDialect")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest(nodes, project_name="shop"):
    m = mt()
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def _entity(columns, checks=None):
    return mt().Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        meta={},
        columns=columns,
        checks=checks or [],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def _table(columns, checks=None, meta=None):
    return mt().Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        meta=meta or {},
        columns=columns,
        checks=checks or [],
        renamed_from=None,
        original_file_path=None,
    )


def _col(**kw):
    return mt().Column(**kw)


def _check(name, expression):
    return mt().Check(name=name, expression=expression)


def _changes_for(cs, rel="core.t"):
    return [c for c in field(cs, "changes") if field(c, "relation_key") == rel]


def _run(desired, catalog_node, previous=None):
    manifest = _manifest([desired])
    catalog = _manifest([catalog_node], project_name=None)
    modes = {"entity.shop.t": {c.name: "native" for c in desired.checks}}
    return diff_engine.diff(
        manifest,
        catalog,
        dc().BaseDialect(),
        modes,
        previous=previous,
    )


def _check_catalog():
    return _table(
        [_col(name="k", type="integer")],
        checks=[
            _check("ck_bad", "k >>> 1 ((("),
            _check("ck_good", "k > 1"),
        ],
    )


def test_unparsable_check_left_alone_without_previous():
    desired = _entity([_col(name="k", type="integer")])
    cs = _run(desired, _check_catalog())
    changes = _changes_for(cs)
    assert len(field(cs, "changes")) == 1
    assert len(changes) == 1
    ch = changes[0]
    assert field(ch, "kind") == "drop_constraint"
    assert field(ch, "constraint") == "ck_good"
    assert list(field(cs, "unmanaged")) == ["check ck_bad on core.t"]


def test_unparsable_check_dropped_when_previous_has_it():
    desired = _entity([_col(name="k", type="integer")])
    prev_node = _entity(
        [_col(name="k", type="integer")],
        checks=[_check("ck_bad", "k >>> 1 (((")],
    )
    previous = _manifest([prev_node])
    cs = _run(desired, _check_catalog(), previous=previous)
    drops = [c for c in _changes_for(cs) if field(c, "kind") == "drop_constraint"]
    assert sorted(field(c, "constraint") for c in drops) == ["ck_bad", "ck_good"]
    assert "check ck_bad on core.t" not in list(field(cs, "unmanaged"))


def _default_catalog():
    text = "'a\\b' || 'c'"
    col = _col(name="c", type="string", default=text)
    col.default_printed = text
    return _table(
        [col],
        meta={"unmodelled": [{"kind": "default", "name": "c", "reason": "r"}]},
    )


def test_unmodelled_default_left_alone_when_desired_has_none():
    desired = _entity([_col(name="c", type="string", default=None)])
    cs = _run(desired, _default_catalog())
    assert list(field(cs, "changes")) == []
    assert list(field(cs, "unmanaged")) == ["default c on core.t"]


def test_unmodelled_default_altered_when_desired_has_one():
    desired = _entity([_col(name="c", type="string", default="'x'")])
    cs = _run(desired, _default_catalog())
    changes = _changes_for(cs)
    assert len(changes) == 1
    ch = changes[0]
    assert field(ch, "kind") == "alter_column_default"
    assert field(ch, "column") == "c"
    assert list(field(cs, "unmanaged")) == []