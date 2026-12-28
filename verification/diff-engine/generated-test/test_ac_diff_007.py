# hotdocs-criterion: sha256:efb096b8c49de21fcbf42d1a8d5a04a00740261c382fe35e9cfb24f8d61c21ad
"""AC-DIFF-007: checks matched by name (constraint_names true) or by
equivalent expression (constraint_names false)."""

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


def _gen_candidates():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve() / "x")
    for start in starts:
        for p in start.parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dep_path(slug)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None:
            return existing
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


_DEPS = {}


def _deps():
    if not _DEPS:
        _DEPS["mt"] = _load_dependency("manifest-types")
        _DEPS["dc"] = _load_dependency("dialect-core")
    return _DEPS["mt"], _DEPS["dc"]


def _dialect(constraint_names):
    _, dc = _deps()
    caps = dataclasses.replace(
        dc.BaseDialect.capabilities,
        dialect="duckdb",
        constraint_names=constraint_names,
    )

    class FakeDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = caps

    FakeDialect.capabilities = caps
    return FakeDialect()


UID = "entity.shop.t"
SCHEMA = "main"
REL = "main.t"


def _entity(check_name, expression):
    mt, _ = _deps()
    return mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        schema=SCHEMA,
        columns=[mt.Column(name="amount", type="integer", nullable=True)],
        checks=[mt.Check(name=check_name, expression=expression, enforcement="auto")],
        original_file_path="models/t.yml",
    )


def _manifest(node):
    mt, _ = _deps()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def _catalog(check_name, expression):
    mt, _ = _deps()
    node = mt.Node(
        unique_id="table." + REL,
        resource_type="table",
        package=None,
        name="t",
        schema=SCHEMA,
        columns=[mt.Column(name="amount", type="integer", nullable=True)],
        checks=[mt.Check(name=check_name, expression=expression, enforcement="auto")],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def _summary(changes):
    return [
        (
            field(c, "kind"),
            field(c, "constraint"),
            field(c, "constraint_kind"),
            field(c, "relation_key"),
        )
        for c in changes
    ]


def test_named_check_with_changed_expression_is_dropped_then_added():
    manifest = _manifest(_entity("ck_t_1", "amount >= 0"))
    previous = _manifest(_entity("ck_t_1", "amount > 0"))
    catalog = _catalog("ck_t_1", "(amount > 0)")
    modes = {UID: {"ck_t_1": "native"}}

    result = diff_engine.diff(
        manifest, catalog, _dialect(True), modes, previous=previous
    )
    changes = list(field(result, "changes"))
    check_changes = [
        c
        for c in changes
        if field(c, "constraint_kind") == "check"
        or field(c, "constraint") == "ck_t_1"
    ]
    assert _summary(check_changes) == [
        ("drop_constraint", "ck_t_1", "check", REL),
        ("add_constraint", "ck_t_1", "check", REL),
    ], _summary(changes)


def test_unnamed_check_with_equivalent_expression_gives_no_change():
    manifest = _manifest(_entity("ck_t_1", "amount >= 0"))
    catalog = _catalog("t_amount_check", "(amount >= 0)")
    modes = {UID: {"ck_t_1": "native"}}

    result = diff_engine.diff(manifest, catalog, _dialect(False), modes)
    changes = list(field(result, "changes"))
    check_changes = [
        c
        for c in changes
        if field(c, "constraint_kind") == "check"
        or field(c, "constraint") in ("ck_t_1", "t_amount_check")
    ]
    assert check_changes == [], _summary(check_changes)