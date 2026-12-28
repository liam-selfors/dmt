# hotdocs-criterion: sha256:65395380b5e233c8f36ad9465cbe9037ece9debdd9664600c5dc50f57029f73a
import dataclasses
import functools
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


def _load_package(path, module_name):
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=[os.path.dirname(path)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dirs():
    dirs = []
    for p in Path(diff_engine.__file__).resolve().parents:
        if p.name == "gen":
            dirs.append(p)
            break
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir() and cwd_gen not in dirs:
        dirs.append(cwd_gen)
    return dirs


@functools.lru_cache(maxsize=None)
def _dep(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path, is_pkg = flat, False
        elif pkg.is_file():
            path, is_pkg = pkg, True
        else:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            f = getattr(existing, "__file__", None)
            if f and os.path.realpath(f) == os.path.realpath(str(path)):
                return existing
        if is_pkg:
            return _load_package(str(path), module_name)
        return load_module(str(path), module_name)
    raise RuntimeError("dependency not found: " + slug)


def mt():
    return _dep("manifest-types")


def dc():
    return _dep("dialect-core")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@functools.lru_cache(maxsize=None)
def _dialect_class(constraint_names):
    base = dc().BaseDialect
    caps = dataclasses.replace(
        base.capabilities if not isinstance(base.__dict__.get("capabilities"), property)
        else base().capabilities,
        dialect="duckdb",
        constraint_names=constraint_names,
    )
    cls_name = "NamesDialect" if constraint_names else "NoNamesDialect"
    return type(cls_name, (base,), {"name": "duckdb", "variant": None, "capabilities": caps})


def names_dialect():
    return _dialect_class(True)()


def nonames_dialect():
    return _dialect_class(False)()


UID = "entity.shop.t"
CK = "ck_t_status_values"


def entity_manifest(values):
    m = mt()
    col = m.Column(name="status", type="integer", nullable=True, accepted_values=list(values))
    node = m.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[col],
        checks=[],
        original_file_path="models/t.yml",
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def catalog_manifest(checks):
    m = mt()
    col = m.Column(name="status", type="integer", nullable=True)
    node = m.Node(
        unique_id="table.core.t",
        resource_type="table",
        name="t",
        schema="core",
        columns=[col],
        checks=[m.Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )
    return m.Manifest(
        metadata=m.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


MODES = {UID: {CK: "native"}}


def check_changes(cs):
    return [c for c in field(cs, "changes") if field(c, "constraint_kind") == "check"]


def test_accepted_value_check_rendering_is_as_expected():
    m = entity_manifest(["a", "b"])
    checks = names_dialect().accepted_value_checks(m.nodes[UID])
    assert [(field(c, "name"), field(c, "expression")) for c in checks] == [
        (CK, "status IN ('a', 'b')")
    ]


def test_first_named_match_equivalent_gives_no_check_changes():
    manifest = entity_manifest(["a", "b"])
    catalog = catalog_manifest([(CK, "(status IN ('a', 'b'))")])
    cs = diff_engine.diff(manifest, catalog, names_dialect(), MODES, previous=manifest)
    assert check_changes(cs) == []


def test_second_unnamed_match_by_expression_gives_no_check_changes():
    manifest = entity_manifest(["a", "b"])
    catalog = catalog_manifest([("t_status_check", "(status IN ('a', 'b'))")])
    cs = diff_engine.diff(manifest, catalog, nonames_dialect(), MODES)
    assert check_changes(cs) == []


def test_third_changed_expression_drops_then_adds():
    manifest = entity_manifest(["a", "b"])
    previous = entity_manifest(["a"])
    catalog = catalog_manifest([(CK, "(status IN ('a'))")])
    cs = diff_engine.diff(manifest, catalog, names_dialect(), MODES, previous=previous)
    got = [(field(c, "kind"), field(c, "constraint")) for c in check_changes(cs)]
    assert got == [("drop_constraint", CK), ("add_constraint", CK)]


def test_empty_catalog_checks_gives_exactly_one_add_constraint():
    manifest = entity_manifest(["a", "b"])
    catalog = catalog_manifest([])
    cs = diff_engine.diff(manifest, catalog, names_dialect(), MODES, previous=manifest)
    adds = [c for c in field(cs, "changes") if field(c, "kind") == "add_constraint"]
    assert len(adds) == 1
    assert field(adds[0], "constraint") == CK
    got = [(field(c, "kind"), field(c, "constraint")) for c in check_changes(cs)]
    assert got == [("add_constraint", CK)]