# hotdocs-criterion: sha256:b50254bba56bc2a02520443dfc85c804ad99ea5e4e2efef3a33fbe8a1a9160ae
import copy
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


def _gen_candidates():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            cands = []
            if p.name == "gen" and p.is_dir():
                cands.append(p)
            if (p / "gen").is_dir():
                cands.append(p / "gen")
            for c in cands:
                if c not in seen:
                    seen.append(c)
    return seen


def _dependency_path(slug):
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


_CACHE = {}


def dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dependency_path(slug)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None or (
            existing_file
            and os.path.realpath(existing_file) == os.path.realpath(str(path))
        ):
            _CACHE[slug] = existing
            return existing
    assert path is not None, "cannot locate dependency " + slug
    module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


ENTITY_ID = "entity.shop.t"
TABLE_ID = "table.core.t"
CHECK_NAME = "ck_t_status_values"
CONSTRAINT_KINDS = ("drop_constraint", "add_constraint", "validate_constraint")
MODES = {ENTITY_ID: {CHECK_NAME: "native"}}


def make_entity(accepted):
    mt = dep("manifest-types")
    return mt.Node(
        unique_id=ENTITY_ID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(
                name="status",
                type="string",
                nullable=True,
                accepted_values=list(accepted),
            ),
        ],
        checks=[],
        original_file_path="models/t.yml",
    )


def make_manifest(node):
    mt = dep("manifest-types")
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={ENTITY_ID: node},
    )


def make_catalog(checks):
    mt = dep("manifest-types")
    node = mt.Node(
        unique_id=TABLE_ID,
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(
                name="status",
                type="string",
                nullable=True,
                meta={"physical_type": "VARCHAR"},
            ),
        ],
        checks=[mt.Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={TABLE_ID: node},
    )


def make_dialect(constraint_names):
    dc = dep("dialect-core")
    d = dc.BaseDialect()
    caps = copy.deepcopy(d.capabilities)
    caps.constraint_names = constraint_names
    d.capabilities = caps
    return d


def constraint_changes(cs):
    return [c for c in field(cs, "changes") if field(c, "kind") in CONSTRAINT_KINDS]


def change_name(c):
    name = field(c, "constraint")
    if name is None:
        detail = field(c, "detail") or {}
        name = detail.get("name")
    return name


def test_real_accepted_value_checks_rendering():
    entity = make_entity(["a", "b"])
    checks = make_dialect(True).accepted_value_checks(entity)
    assert [(field(c, "name"), field(c, "expression")) for c in checks] == [
        (CHECK_NAME, "status IN ('a', 'b')")
    ]


def test_named_match_equivalent_gives_no_check_changes():
    manifest = make_manifest(make_entity(["a", "b"]))
    previous = make_manifest(make_entity(["a", "b"]))
    catalog = make_catalog([(CHECK_NAME, "(status IN ('a', 'b'))")])
    cs = diff_engine.diff(manifest, catalog, make_dialect(True), MODES, previous=previous)
    assert constraint_changes(cs) == []


def test_unnamed_match_by_expression_gives_no_check_changes():
    manifest = make_manifest(make_entity(["a", "b"]))
    catalog = make_catalog([("t_status_check", "(status IN ('a', 'b'))")])
    cs = diff_engine.diff(manifest, catalog, make_dialect(False), MODES)
    assert constraint_changes(cs) == []


def test_named_match_changed_expression_drops_then_adds():
    manifest = make_manifest(make_entity(["a", "b"]))
    previous = make_manifest(make_entity(["a"]))
    catalog = make_catalog([(CHECK_NAME, "(status IN ('a'))")])
    cs = diff_engine.diff(manifest, catalog, make_dialect(True), MODES, previous=previous)
    got = [(field(c, "kind"), change_name(c)) for c in constraint_changes(cs)]
    assert got == [
        ("drop_constraint", CHECK_NAME),
        ("add_constraint", CHECK_NAME),
    ]


def test_empty_catalog_checks_gives_one_add_constraint():
    manifest = make_manifest(make_entity(["a", "b"]))
    previous = make_manifest(make_entity(["a", "b"]))
    catalog = make_catalog([])
    cs = diff_engine.diff(manifest, catalog, make_dialect(True), MODES, previous=previous)
    adds = [c for c in field(cs, "changes") if field(c, "kind") == "add_constraint"]
    assert len(adds) == 1
    assert change_name(adds[0]) == CHECK_NAME