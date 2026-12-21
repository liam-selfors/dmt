# hotdocs-criterion: sha256:8c5ecd9c0625af403f5329494780dd66a1ba73103e7c452d2bd7dc93e2aeda13
import copy
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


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
    try:
        for p in Path(migration_planner.__file__).resolve().parents:
            if p.name == "gen" and p not in seen:
                seen.append(p)
    except Exception:
        pass
    for start in (Path(__file__).resolve(), Path(os.getcwd()).resolve()):
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in seen:
                seen.append(cand)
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
    raise RuntimeError("cannot locate dependency " + repr(slug))


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


_DEPS = {}


def deps():
    if not _DEPS:
        _DEPS["manifest_types"] = load_dep("manifest-types")
        _DEPS["dialect_core"] = load_dep("dialect-core")
    return _DEPS["dialect_core"], _DEPS["manifest_types"]


_LAKE = {}


def lake_class():
    if "cls" in _LAKE:
        return _LAKE["cls"]
    dialect_core, _ = deps()

    class LakeDialect(dialect_core.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "lake"
            self.variant = None
            caps = copy.deepcopy(self.capabilities)
            if dataclasses.is_dataclass(caps):
                caps = dataclasses.replace(caps, dialect="lake", constraint_names=False)
            else:
                caps.dialect = "lake"
                caps.constraint_names = False
            self.capabilities = caps

        def drop_constraint(self, n, kind, name):
            raise dialect_core.UnsupportedOperation("drop_constraint is not supported on lake")

    _LAKE["cls"] = LakeDialect
    return LakeDialect


def make_dialect():
    return lake_class()()


UID = "entity.shop.t"


def _catalog():
    _, mt = deps()
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        description="",
        columns=[
            mt.Column(name="id", type="integer", nullable=True, description="",
                      meta={"physical_type": "INTEGER"}),
            mt.Column(name="kind", type="string", nullable=True, description="",
                      meta={"physical_type": "VARCHAR"}),
        ],
        checks=[mt.Check(name="t_kind_check", expression="(kind IN ('a', 'b'))")],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def _manifest(extra=False):
    _, mt = deps()
    columns = [
        mt.Column(name="id", type="integer", nullable=True, description=""),
        mt.Column(name="kind", type="string", nullable=True, description="",
                  accepted_values=["a", "b", "c"]),
    ]
    if extra:
        columns.append(mt.Column(name="note", type="string", nullable=True, description=""))
    node = mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        description="The t table" if extra else "",
        columns=columns,
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def test_widening_accepted_values_rebuild_is_safe():
    manifest = _manifest()
    catalog = _catalog()
    p = migration_planner.plan(manifest, catalog, make_dialect())

    steps = field(p, "steps")
    assert steps
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "safe"
    assert field(p, "has_destructive") is False

    summary = field(p, "summary")
    assert field(summary, "safe") == 1
    assert field(summary, "destructive") == 0

    modes = field(p, "enforcement")[UID]
    expected_manifest = _manifest()
    expected_catalog = _catalog()
    expected_dialect = make_dialect().bind(expected_manifest)
    expected = expected_dialect.rebuild_table(
        field(expected_catalog, "nodes")["table.core.t"],
        field(expected_manifest, "nodes")[UID],
        modes,
    )
    assert [field(s, "sql") for s in steps] == list(expected)

    warnings = field(p, "warnings")
    joined = "\n".join(str(w) for w in warnings)
    assert "core.t" in joined
    assert "drop_constraint not supported on lake" in joined


def test_widening_with_nullable_column_and_description_is_safe():
    manifest = _manifest(extra=True)
    catalog = _catalog()
    p = migration_planner.plan(manifest, catalog, make_dialect())

    steps = field(p, "steps")
    rebuilds = [s for s in steps if field(s, "kind") == "rebuild_table"]
    assert rebuilds
    for s in rebuilds:
        assert field(s, "classification") == "safe"
    assert field(p, "has_destructive") is False