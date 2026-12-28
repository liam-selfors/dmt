# hotdocs-criterion: sha256:ef4d60f9a3c3d8853ca4fff7189d397a391016a65c72e16b33fc2e65cb007a77
"""AC-DIFF-016: checks matched by name or by equivalent expression (R-DIFF-007)."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    here = Path(diff_engine.__file__).resolve()
    roots = []
    for p in here.parents:
        if p.name == "gen":
            roots.append(p)
    for p in here.parents:
        roots.append(p / "gen")
        roots.append(p)
    out = []
    for root in roots:
        base = root / slug
        out.append(base / (module_name + ".py"))
        out.append(base / module_name / "__init__.py")
    return out


_DEPS = {}


def _dep(slug, required_attr):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        _DEPS[slug] = existing
        return existing
    for path in _candidate_paths(slug):
        if path.is_file():
            existing = sys.modules.get(module_name)
            if existing is not None:
                existing_file = getattr(existing, "__file__", None)
                if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                    _DEPS[slug] = existing
                    return existing
            mod = load_module(str(path), module_name)
            _DEPS[slug] = mod
            return mod
    raise RuntimeError("cannot locate dependency " + slug)


def _mt():
    return _dep("manifest-types", "Manifest")


def _dc():
    return _dep("dialect-core", "BaseDialect")


def _make_dialect(name, constraint_names):
    dc = _dc()

    class FakeDialect(dc.BaseDialect):
        pass

    FakeDialect.name = name
    FakeDialect.variant = None

    d = FakeDialect()
    base_caps = dc.BaseDialect.capabilities
    if not dataclasses.is_dataclass(base_caps):
        base_caps = dc.BaseDialect().capabilities
    d.capabilities = dataclasses.replace(
        base_caps, dialect=name, constraint_names=constraint_names
    )
    return d


SCHEMA = "core"
UID = "entity.shop.t"
TABLE_UID = "table.core.t"


def _columns():
    mt = _mt()
    return [
        mt.Column(name="a", type="integer"),
        mt.Column(name="b", type="integer"),
        mt.Column(name="x", type="integer"),
        mt.Column(name="amount", type="decimal(12,2)"),
    ]


def _entity_manifest(check_name, expression, adapter):
    mt = _mt()
    node = mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema=SCHEMA,
        columns=_columns(),
        checks=[mt.Check(name=check_name, expression=expression, enforcement="native")],
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type=adapter,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def _catalog(check_name, expression, adapter):
    mt = _mt()
    node = mt.Node(
        unique_id=TABLE_UID,
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema=SCHEMA,
        columns=_columns(),
        checks=[mt.Check(name=check_name, expression=expression)],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type=adapter,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={TABLE_UID: node},
    )


CASES = [
    (1, "D", "a is null or a >= b", "t_a_check", "((a IS NULL) OR (a >= b))", None),
    (2, "D", "a <> 0 and b <= 24", "t_a_check", '(("A" != 0) AND (b <= 24))', None),
    (3, "D", "(a + b) * x > 0", "t_a_check", "((a + (b * x)) > 0)", None),
    (4, "D", "amount >=> 0", "t_a_check", "(AMOUNT >=> 0)", None),
    (5, "D", "amount >=> 0", "t_a_check", "(amount >=> 1)", None),
    (6, "P", "(a >= 0) AND (a <= 10)", "ck_t_1", "((a >= 0) AND (a <= 10))", "a >= 0 and a <= 10"),
    (7, "P", "a >= 0 and a <= 10", "ck_t_1", "((a >= 0) AND (a < 10))", "a >= 0 and a < 10"),
]

EXPECTED = {
    1: [],
    2: [],
    3: [("drop_constraint", "t_a_check"), ("add_constraint", "ck_t_1")],
    4: [],
    5: [("drop_constraint", "t_a_check"), ("add_constraint", "ck_t_1")],
    6: [],
    7: [("drop_constraint", "ck_t_1"), ("add_constraint", "ck_t_1")],
}


@pytest.mark.parametrize(
    "number,dialect_key,desired,catalog_name,catalog_expr,previous_expr", CASES
)
def test_check_matching(number, dialect_key, desired, catalog_name, catalog_expr, previous_expr):
    if dialect_key == "D":
        dialect = _make_dialect("duckdb", False)
        adapter = "duckdb"
    else:
        dialect = _make_dialect("postgres", True)
        adapter = "postgres"

    manifest = _entity_manifest("ck_t_1", desired, adapter)
    catalog = _catalog(catalog_name, catalog_expr, adapter)
    if previous_expr is None:
        previous = manifest
    else:
        previous = _entity_manifest("ck_t_1", previous_expr, adapter)

    modes = {UID: {"ck_t_1": "native"}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)
    changes = field(result, "changes")

    check_changes = [
        (field(c, "kind"), field(c, "constraint"))
        for c in changes
        if field(c, "constraint_kind") == "check"
    ]
    assert check_changes == EXPECTED[number], (
        "case " + str(number) + ": got " + repr(check_changes)
    )