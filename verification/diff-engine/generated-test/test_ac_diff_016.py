# hotdocs-criterion: sha256:a262d035cbee0cf64706bd9fa83d5dc82d7999ce49797a762e4824eb1e533397
"""AC-DIFF-016: check matching by name or by equivalent expression (R-DIFF-007)."""

import copy
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import diff_engine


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
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if path is None:
        if existing is not None:
            return existing
        raise RuntimeError("cannot locate dependency " + slug)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


_DEPS = {}


def deps():
    if not _DEPS:
        _DEPS["mt"] = _dep("manifest-types")
        _DEPS["dc"] = _dep("dialect-core")
    return _DEPS["mt"], _DEPS["dc"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UID = "entity.shop.t"

COLUMNS = [
    ("a", "integer", "INTEGER"),
    ("b", "integer", "INTEGER"),
    ("x", "integer", "INTEGER"),
    ("amount", "decimal(12,2)", "DECIMAL(12,2)"),
]


def make_dialect(name, constraint_names):
    _, dc = deps()

    class _Dialect(dc.BaseDialect):
        pass

    _Dialect.name = name
    d = _Dialect()
    try:
        d.name = name
    except Exception:
        pass
    caps = d.capabilities
    if dataclasses.is_dataclass(caps):
        caps = dataclasses.replace(caps, dialect=name, constraint_names=constraint_names)
    elif isinstance(caps, dict):
        caps = dict(caps)
        caps["dialect"] = name
        caps["constraint_names"] = constraint_names
    else:
        caps = copy.copy(caps)
        caps.dialect = name
        caps.constraint_names = constraint_names
    d.capabilities = caps
    return d


def entity_node(check_name, expression):
    mt, _ = deps()
    return mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[mt.Column(name=n, type=t) for n, t, _ in COLUMNS],
        checks=[mt.Check(name=check_name, expression=expression, enforcement="native")],
        original_file_path="models/t.yml",
    )


def make_manifest(check_name, expression, adapter):
    mt, _ = deps()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type=adapter,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: entity_node(check_name, expression)},
    )


def make_catalog(check_name, expression, adapter):
    mt, _ = deps()
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name=n, type=t, meta={"physical_type": p}) for n, t, p in COLUMNS
        ],
        checks=[mt.Check(name=check_name, expression=expression)],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type=adapter,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


SAME = "__same_as_desired__"

CASES = [
    (1, "D", "a is null or a >= b", ("t_a_check", "((a IS NULL) OR (a >= b))"), SAME),
    (2, "D", "a <> 0 and b <= 24", ("t_a_check", '(("A" != 0) AND (b <= 24))'), SAME),
    (3, "D", "(a + b) * x > 0", ("t_a_check", "((a + (b * x)) > 0)"), SAME),
    (4, "D", "amount >=> 0", ("t_a_check", "(AMOUNT >=> 0)"), SAME),
    (5, "D", "amount >=> 0", ("t_a_check", "(amount >=> 1)"), SAME),
    (6, "P", "(a >= 0) AND (a <= 10)", ("ck_t_1", "((a >= 0) AND (a <= 10))"),
     "a >= 0 and a <= 10"),
    (7, "P", "a >= 0 and a <= 10", ("ck_t_1", "((a >= 0) AND (a < 10))"),
     "a >= 0 and a < 10"),
]


def run_case(dialect_key, desired, catalog_check, previous_expr):
    if dialect_key == "D":
        dialect = make_dialect("duckdb", False)
        adapter = "duckdb"
    else:
        dialect = make_dialect("postgres", True)
        adapter = "postgres"
    manifest = make_manifest("ck_t_1", desired, adapter)
    catalog = make_catalog(catalog_check[0], catalog_check[1], adapter)
    if previous_expr == SAME:
        previous = copy.deepcopy(manifest)
    else:
        previous = make_manifest("ck_t_1", previous_expr, adapter)
    modes = {UID: {"ck_t_1": "native"}}
    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)
    changes = field(result, "changes")
    out = []
    for c in changes:
        kind = field(c, "kind")
        if kind not in ("add_constraint", "drop_constraint"):
            continue
        detail = field(c, "detail") or {}
        if kind == "drop_constraint":
            name = detail.get("name") if isinstance(detail, dict) else None
            if name is None:
                name = field(c, "constraint")
        else:
            name = field(c, "constraint")
        out.append((kind, name))
    return out


@pytest.mark.parametrize(
    "num,dialect_key,desired,catalog_check,previous_expr",
    CASES,
    ids=["case%d" % c[0] for c in CASES],
)
def test_ac_diff_016(num, dialect_key, desired, catalog_check, previous_expr):
    checks = run_case(dialect_key, desired, catalog_check, previous_expr)
    if num in (1, 2, 4, 6):
        assert checks == []
    elif num in (3, 5):
        assert sorted(checks) == sorted(
            [("add_constraint", "ck_t_1"), ("drop_constraint", "t_a_check")]
        )
    elif num == 7:
        assert checks == [("drop_constraint", "ck_t_1"), ("add_constraint", "ck_t_1")]