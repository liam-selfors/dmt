# hotdocs-criterion: sha256:914ad3dff28079f975520fd3a476d18accbb6239d7520f18d4890fba8f40d01c
"""AC-PLAN-004: foreign keys in a cycle are left out of create_table and added
in the add_constraint phase; a dialect that cannot add a foreign key to an
existing table makes plan raise PlanError."""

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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            roots.append(p)
        roots.append(p / "gen")
    roots.append(Path(os.getcwd()).resolve() / "gen")
    roots.append(Path(__file__).resolve().parent / "gen")
    for p in Path(__file__).resolve().parents:
        roots.append(p / "gen")
    seen = set()
    for root in roots:
        base = root / slug
        for path in (base / (module_name + ".py"), base / module_name / "__init__.py"):
            key = str(path)
            if key in seen:
                continue
            seen.add(key)
            if path.is_file():
                yield path


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    for path in _candidate_paths(slug):
        return load_module(str(path), module_name)
    pytest.fail("cannot locate dependency " + slug)


def _deps():
    return _load_dependency("manifest-types"), _load_dependency("dialect-core")


def _column(name):
    return {
        "name": name, "type": "bigint", "nullable": False, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _entity(name, other):
    uid = "entity.shop." + name
    return {
        "unique_id": uid, "resource_type": "entity", "package": "shop",
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": {},
        "columns": [_column("id"), _column(other + "_id")],
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [{
            "name": "fk_" + name + "_" + other,
            "columns": [other + "_id"],
            "ref_unique_id": "entity.shop." + other,
            "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
        "checks": [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": "models/" + name + ".yml",
    }


def _manifest(manifest_types):
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.a": _entity("a", "b"),
            "entity.shop.b": _entity("b", "a"),
        },
    })


def _catalog(manifest_types):
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    })


def _lite_dialect(dialect_core):
    class LiteDialect(dialect_core.BaseDialect):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.name = "lite"
            caps = self.capabilities
            if isinstance(caps, dict):
                caps = dict(caps)
                alter_add = dict(caps["alter_add"])
                alter_add["foreign_key"] = False
                caps["alter_add"] = alter_add
                caps["dialect"] = "lite"
                self.capabilities = caps
            else:
                alter_add = dict(caps.alter_add)
                alter_add["foreign_key"] = False
                self.capabilities = dataclasses.replace(
                    caps, dialect="lite", alter_add=alter_add
                )

        def add_constraint(self, n, kind, k, m, *, not_valid=False):
            if kind == "foreign_key":
                raise dialect_core.UnsupportedOperation(
                    "lite cannot add a foreign key to an existing table"
                )
            return super().add_constraint(n, kind, k, m, not_valid=not_valid)

    return LiteDialect()


def test_cyclic_foreign_keys_added_in_add_constraint_phase():
    manifest_types, dialect_core = _deps()
    p = migration_planner.plan(
        _manifest(manifest_types), _catalog(manifest_types), dialect_core.BaseDialect()
    )
    steps = list(field(p, "steps"))
    phases = [field(s, "phase") for s in steps]

    for uid in ("entity.shop.a", "entity.shop.b"):
        creates = [
            s for s in steps
            if field(s, "phase") == "create_table" and field(s, "unique_id") == uid
            and field(s, "sql").lstrip().upper().startswith("CREATE TABLE")
        ]
        assert len(creates) == 1, (uid, [field(s, "sql") for s in steps])
        assert "FOREIGN KEY" not in field(creates[0], "sql").upper()

    for s in steps:
        if field(s, "phase") == "create_table":
            assert "FOREIGN KEY" not in field(s, "sql").upper(), field(s, "sql")

    fk_steps = [s for s in steps if "FOREIGN KEY" in field(s, "sql").upper()]
    assert all(field(s, "phase") == "add_constraint" for s in fk_steps), [
        (field(s, "phase"), field(s, "sql")) for s in fk_steps
    ]

    fk_a = [s for s in fk_steps if "fk_a_b" in field(s, "sql")]
    fk_b = [s for s in fk_steps if "fk_b_a" in field(s, "sql")]
    assert len(fk_a) == 1 and len(fk_b) == 1, [field(s, "sql") for s in steps]
    assert field(fk_a[0], "unique_id") == "entity.shop.a"
    assert field(fk_b[0], "unique_id") == "entity.shop.b"
    for s in fk_a + fk_b:
        sql = field(s, "sql").upper()
        assert sql.startswith("ALTER TABLE")
        assert "ADD CONSTRAINT" in sql

    last_create = max(i for i, ph in enumerate(phases) if ph == "create_table")
    first_fk = min(steps.index(s) for s in fk_steps)
    assert last_create < first_fk


def test_cycle_on_dialect_without_alter_add_foreign_key_raises():
    manifest_types, dialect_core = _deps()
    with pytest.raises(migration_planner.PlanError) as excinfo:
        migration_planner.plan(
            _manifest(manifest_types), _catalog(manifest_types), _lite_dialect(dialect_core)
        )
    text = str(excinfo.value)
    assert "foreign key cycle" in text
    assert "enforcement: test" in text