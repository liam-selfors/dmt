# hotdocs-criterion: sha256:ea4a56dd30f1c8606fe703619c1e05f7743903ab7eb9c1347e296dc2f5c5bd8a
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
    dirs = []
    try:
        here = Path(migration_planner.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
                break
    except Exception:
        pass
    try:
        for p in Path(__file__).resolve().parents:
            g = p / "gen"
            if g.is_dir():
                dirs.append(g)
                break
    except Exception:
        pass
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    return dirs


def _dep_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _candidate_gen_dirs():
        path = _dep_path(gen, slug)
        if path is not None:
            return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _deps():
    return _load_dep("manifest-types"), _load_dep("dialect-core")


def _column(mt, name):
    return mt.Column(name=name, type="bigint", nullable=False)


def _entity(mt, name, other):
    uid = "entity.shop." + name
    return mt.Node(
        unique_id=uid,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        columns=[_column(mt, "id"), _column(mt, other + "_id")],
        primary_key=mt.KeyConstraint(name="pk_" + name, columns=["id"], enforcement="auto"),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_" + name + "_" + other,
                columns=[other + "_id"],
                ref_unique_id="entity.shop." + other,
                referenced_columns=["id"],
                enforcement="auto",
            )
        ],
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt):
    a = _entity(mt, "a", "b")
    b = _entity(mt, "b", "a")
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={a.unique_id: a, b.unique_id: b},
    )


def _catalog(mt):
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
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            base_caps = self.capabilities
            alter_add = dict(base_caps.alter_add)
            alter_add["foreign_key"] = False
            self.capabilities = dataclasses.replace(base_caps, dialect="lite", alter_add=alter_add)
            self.name = "lite"

        def add_constraint(self, n, kind, k, m):
            if kind == "foreign_key" and not self.capabilities.alter_add.get("foreign_key", True):
                raise dc.UnsupportedOperation(
                    "foreign key cannot be added to an existing table on lite"
                )
            return super().add_constraint(n, kind, k, m)

    LiteDialect.name = "lite"
    return LiteDialect()


def test_cyclic_foreign_keys_deferred_to_add_constraint_phase():
    mt, dc = _deps()
    p = migration_planner.plan(_manifest(mt), _catalog(mt), dc.BaseDialect())
    steps = list(field(p, "steps"))
    assert steps

    create_steps = [s for s in steps if field(s, "phase") == "create_table"]
    created_ids = {field(s, "unique_id") for s in create_steps}
    assert "entity.shop.a" in created_ids
    assert "entity.shop.b" in created_ids
    for s in create_steps:
        if field(s, "unique_id") in ("entity.shop.a", "entity.shop.b"):
            sql = field(s, "sql")
            assert "FOREIGN KEY" not in sql.upper()
            assert "fk_a_b" not in sql
            assert "fk_b_a" not in sql

    add_steps = [s for s in steps if field(s, "phase") == "add_constraint"]
    fk_ab = [s for s in add_steps if "fk_a_b" in field(s, "sql")]
    fk_ba = [s for s in add_steps if "fk_b_a" in field(s, "sql")]
    assert fk_ab, "fk_a_b not added in add_constraint phase"
    assert fk_ba, "fk_b_a not added in add_constraint phase"
    for s in fk_ab + fk_ba:
        assert "FOREIGN KEY" in field(s, "sql").upper()
        assert "ADD CONSTRAINT" in field(s, "sql").upper()
    assert field(fk_ab[0], "unique_id") == "entity.shop.a"
    assert field(fk_ba[0], "unique_id") == "entity.shop.b"

    for s in steps:
        if field(s, "phase") != "add_constraint":
            sql = field(s, "sql")
            assert "fk_a_b" not in sql
            assert "fk_b_a" not in sql

    max_create = max(field(s, "index") for s in create_steps)
    for s in fk_ab + fk_ba:
        assert field(s, "index") > max_create


def test_cyclic_foreign_key_unsupported_raises_plan_error():
    mt, dc = _deps()
    with pytest.raises(migration_planner.PlanError) as exc_info:
        migration_planner.plan(_manifest(mt), _catalog(mt), _lite_dialect(dc))
    text = str(exc_info.value)
    assert "foreign key cycle" in text
    assert "enforcement: test" in text
    messages = exc_info.value.messages
    joined = "\n".join(messages)
    assert "foreign key cycle" in joined
    assert "enforcement: test" in joined