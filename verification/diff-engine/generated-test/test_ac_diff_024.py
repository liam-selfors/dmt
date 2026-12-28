# hotdocs-criterion: sha256:11ed98e2f2a526c5bb85c7b9fdf36a9f17588113c5f74b503664ac6276d60283
import dataclasses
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
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def load_dependency(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and Path(existing_file).resolve() == path.resolve():
                return existing
        return load_module(str(path), module_name)
    raise RuntimeError("dependency not found: " + slug)


def make_dialect(dc):
    base_caps = dc.BaseDialect.capabilities
    if not dataclasses.is_dataclass(base_caps):
        base_caps = dc.BaseDialect().capabilities
    caps = dataclasses.replace(base_caps, dialect="duckdb", constraint_names=False)

    class FakeDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = caps

    return FakeDialect()


def build(mt):
    entity = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[
            mt.Column(name="kind", type="string", accepted_values=["b", "a", "it's"]),
            mt.Column(name="lvl", type="integer", accepted_values=[1, 2, 3]),
        ],
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": entity},
    )
    table = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[
            mt.Column(name="kind", type="string"),
            mt.Column(name="lvl", type="integer"),
        ],
        checks=[
            mt.Check(name="t_kind_check", expression="(kind IN ('a', 'it''s'))"),
            mt.Check(name="t_lvl_check", expression="(lvl IN (1, 2))"),
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": table},
    )
    modes = {"entity.shop.t": {"ck_t_kind_values": "native", "ck_t_lvl_values": "native"}}
    return manifest, catalog, modes


def _detail(change):
    d = field(change, "detail")
    return d if isinstance(d, dict) else dict(d)


def test_ac_diff_024_accepted_values_widen_dropped_checks():
    mt = load_dependency("manifest-types", "Manifest")
    dc = load_dependency("dialect-core", "BaseDialect")
    manifest, catalog, modes = build(mt)
    result = diff_engine.diff(manifest, catalog, make_dialect(dc), modes)
    changes = list(field(result, "changes"))

    def find(kind, constraint):
        return [
            c for c in changes
            if field(c, "kind") == kind and field(c, "constraint") == constraint
        ]

    add_kind = find("add_constraint", "ck_t_kind_values")
    assert len(add_kind) == 1, changes
    assert _detail(add_kind[0]).get("widens") == "t_kind_check"

    add_lvl = find("add_constraint", "ck_t_lvl_values")
    assert len(add_lvl) == 1, changes
    assert _detail(add_lvl[0]).get("widens") == "t_lvl_check"

    for name in ("t_kind_check", "t_lvl_check"):
        drops = find("drop_constraint", name)
        assert len(drops) == 1, changes
        assert "widens" not in _detail(drops[0])