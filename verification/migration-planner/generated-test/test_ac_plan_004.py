# hotdocs-criterion: sha256:44a58a9c24ea0714491c2edd49e653170a76edcd9055f448425d99b3c988cc92
"""AC-PLAN-004: foreign keys in a cycle are added after both tables are created,
and a dialect that cannot add them raises PlanError."""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    here = Path(migration_planner.__file__).resolve()
    dirs = []
    for p in here.parents:
        if p.name == "gen":
            dirs.append(p)
    for p in here.parents:
        g = p / "gen"
        if g.is_dir():
            dirs.append(g)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    return dirs


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        for path in (flat, pkg):
            if path.is_file():
                return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _deps():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")
    return mt, dc


def _entity(mt, name, other):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        schema="core",
        columns=[
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name=other + "_id", type="integer"),
        ],
        primary_key=mt.KeyConstraint(name="pk_" + name, columns=["id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_" + name + "_" + other,
                columns=[other + "_id"],
                ref_unique_id="entity.shop." + other,
                referenced_columns=["id"],
            )
        ],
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
    base_caps = dc.BaseDialect().capabilities
    alter_add = base_caps.alter_add
    if isinstance(alter_add, dict):
        new_alter_add = dict(alter_add)
        new_alter_add["foreign_key"] = False
    else:
        new_alter_add = dataclasses.replace(alter_add, foreign_key=False)
    lite_caps = dataclasses.replace(base_caps, dialect="lite", alter_add=new_alter_add)

    class Lite(dc.BaseDialect):
        name = "lite"
        variant = None

        @property
        def capabilities(self):
            return lite_caps

        @capabilities.setter
        def capabilities(self, value):
            pass

    return Lite()


def test_cyclic_foreign_keys_added_after_create_table():
    mt, dc = _deps()
    p = migration_planner.plan(_manifest(mt), _empty_catalog(mt), dc.BaseDialect())
    steps = list(field(p, "steps"))
    assert steps

    create_steps = [s for s in steps if field(s, "phase") == "create_table"]
    created = {field(s, "unique_id") for s in create_steps if field(s, "kind") == "create_table"}
    assert created == {"entity.shop.a", "entity.shop.b"}
    for s in create_steps:
        assert "FOREIGN KEY" not in field(s, "sql").upper()

    fk_steps = [
        s
        for s in steps
        if field(s, "phase") == "add_constraint" and "FOREIGN KEY" in field(s, "sql").upper()
    ]
    by_uid = {}
    for s in fk_steps:
        by_uid.setdefault(field(s, "unique_id"), []).append(s)
    assert set(by_uid) == {"entity.shop.a", "entity.shop.b"}

    expected = {
        "entity.shop.a": ("fk_a_b", "core.a"),
        "entity.shop.b": ("fk_b_a", "core.b"),
    }
    last_create_index = max(field(s, "index") for s in create_steps)
    for uid, (fk_name, rel) in expected.items():
        uid_steps = by_uid[uid]
        assert len(uid_steps) == 1
        s = uid_steps[0]
        assert field(s, "kind") == "add_constraint"
        assert field(s, "classification") == "additive"
        assert field(s, "relation_key") == rel
        assert field(s, "description") == "add foreign_key " + fk_name + " on " + rel
        assert field(s, "can_be_refused") is False
        assert list(field(s, "reasons")) == []
        assert fk_name in field(s, "sql")
        assert field(s, "index") > last_create_index

    for s in steps:
        if "FOREIGN KEY" in field(s, "sql").upper():
            assert field(s, "phase") == "add_constraint"


def test_cyclic_foreign_keys_unsupported_raises_plan_error():
    mt, dc = _deps()
    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(_manifest(mt), _empty_catalog(mt), _lite_dialect(dc))
    message = str(excinfo.value)
    assert "foreign key cycle" in message
    assert "enforcement: test" in message