# hotdocs-criterion: sha256:739c66819640b1eca7547bd345968de93b84ee0f00086789e4e11a199961fe8e
"""AC-PLAN-004: foreign key cycles are created without inline foreign keys and
added in the add_constraint phase; a dialect that cannot add a foreign key to
an existing table makes plan raise PlanError."""

import dataclasses
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


REQUIRED = {
    "dialect-core": ("BaseDialect", "UnsupportedOperation"),
    "manifest-types": ("Manifest", "Node", "ForeignKey", "new_metadata"),
}


def _has_attrs(mod, attrs):
    return isinstance(mod, types.ModuleType) and all(hasattr(mod, a) for a in attrs)


def _from_loaded(slug):
    attrs = REQUIRED[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if _has_attrs(existing, attrs):
        return existing
    for value in list(vars(migration_planner).values()):
        if _has_attrs(value, attrs):
            return value
    for value in list(sys.modules.values()):
        if value is migration_planner:
            continue
        if _has_attrs(value, attrs):
            return value
    return None


def _candidate_bases(slug):
    bases = []
    planner_file = Path(migration_planner.__file__).resolve()
    starts = list(planner_file.parents)
    cwd = Path.cwd().resolve()
    starts += [cwd] + list(cwd.parents)
    for entry in sys.path:
        try:
            ep = Path(entry or ".").resolve()
        except Exception:
            continue
        starts += [ep] + list(ep.parents)
    for p in starts:
        if p.name == "gen":
            bases.append(p / slug)
        bases.append(p / "gen" / slug)
        bases.append(p / slug)
    seen = []
    for b in bases:
        if b not in seen:
            seen.append(b)
    return seen


def _from_files(slug):
    module_name = slug.replace("-", "_")
    for base in _candidate_bases(slug):
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = None
        if flat.is_file():
            path = flat
        elif pkg.is_file():
            path = pkg
        if path is None:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    for entry in sys.path:
        try:
            ep = Path(entry or ".").resolve()
        except Exception:
            continue
        flat = ep / (module_name + ".py")
        pkg = ep / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    return None


def _trigger_planner_loading():
    try:
        migration_planner.plan(None, None, None)
    except Exception:
        pass


def _dep(slug):
    mod = _from_loaded(slug)
    if mod is not None:
        return mod
    mod = _from_files(slug)
    if mod is not None:
        return mod
    _trigger_planner_loading()
    mod = _from_loaded(slug)
    assert mod is not None, "cannot locate dependency " + slug
    return mod


@pytest.fixture
def deps():
    return _dep("dialect-core"), _dep("manifest-types")


def _entity(mt, name, other):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name=other + "_id", type="bigint", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_" + name, columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_" + name + "_" + other,
                columns=[other + "_id"],
                ref_unique_id="entity.shop." + other,
                referenced_columns=["id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=True,
                enforcement="auto",
            )
        ],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.a": _entity(mt, "a", "b"),
            "entity.shop.b": _entity(mt, "b", "a"),
        },
    )


def _empty_catalog(mt):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
    )


def _lite_dialect(dc):
    class LiteDialect(dc.BaseDialect):
        name = "lite"

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "lite"
            caps = self.capabilities
            alter_add = dict(field(caps, "alter_add"))
            alter_add["foreign_key"] = False
            if dataclasses.is_dataclass(caps):
                self.capabilities = dataclasses.replace(
                    caps, dialect="lite", alter_add=alter_add
                )
            else:
                new_caps = dict(caps)
                new_caps["dialect"] = "lite"
                new_caps["alter_add"] = alter_add
                self.capabilities = new_caps

        def add_constraint(self, n, kind, k, m):
            if kind == "foreign_key":
                raise dc.UnsupportedOperation(
                    "lite cannot add a foreign key to an existing table"
                )
            return super().add_constraint(n, kind, k, m)

    return LiteDialect()


def test_cycle_foreign_keys_added_in_add_constraint_phase(deps):
    dc, mt = deps
    p = migration_planner.plan(_manifest(mt), _empty_catalog(mt), dc.BaseDialect())
    steps = list(field(p, "steps"))

    create_steps = [s for s in steps if field(s, "phase") == "create_table"]
    created_ids = {field(s, "unique_id") for s in create_steps}
    assert "entity.shop.a" in created_ids
    assert "entity.shop.b" in created_ids

    for s in create_steps:
        if field(s, "unique_id") in ("entity.shop.a", "entity.shop.b"):
            sql = field(s, "sql")
            assert "FOREIGN KEY" not in sql.upper(), sql
            assert "fk_a_b" not in sql and "fk_b_a" not in sql, sql

    add_steps = [s for s in steps if field(s, "phase") == "add_constraint"]
    fk_ab = [s for s in add_steps if "fk_a_b" in field(s, "sql")]
    fk_ba = [s for s in add_steps if "fk_b_a" in field(s, "sql")]
    assert len(fk_ab) == 1, [field(s, "sql") for s in add_steps]
    assert len(fk_ba) == 1, [field(s, "sql") for s in add_steps]
    assert "FOREIGN KEY" in field(fk_ab[0], "sql").upper()
    assert "FOREIGN KEY" in field(fk_ba[0], "sql").upper()
    assert field(fk_ab[0], "unique_id") == "entity.shop.a"
    assert field(fk_ba[0], "unique_id") == "entity.shop.b"

    last_create = max(field(s, "index") for s in create_steps)
    for s in fk_ab + fk_ba:
        assert field(s, "index") > last_create


def test_cycle_foreign_key_unsupported_raises_plan_error(deps):
    dc, mt = deps
    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(_manifest(mt), _empty_catalog(mt), _lite_dialect(dc))
    text = str(excinfo.value)
    assert "foreign key cycle" in text
    assert "enforcement: test" in text