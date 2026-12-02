# hotdocs-criterion: sha256:8d922b1f181d0a867b4163ebda88e829c3a7f3edd6260c32219794b3e1b91b12
"""AC-PLAN-013: select plans only the selected entity's changes (R-PLAN-006)."""

import importlib.util
import os
import sys
import types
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


_MARKERS = {
    "manifest-types": ("manifest_from_dict", "new_metadata"),
    "dialect-core": ("BaseDialect", "resolve_enforcement"),
}


def _has_markers(mod, slug):
    if not isinstance(mod, types.ModuleType):
        return False
    try:
        return all(hasattr(mod, a) for a in _MARKERS[slug])
    except Exception:
        return False


def _loaded_module(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if _has_markers(existing, slug):
        return existing
    # A module the planner itself loaded (possibly under another key).
    try:
        for value in list(vars(migration_planner).values()):
            if _has_markers(value, slug):
                return value
    except Exception:
        pass
    for value in list(sys.modules.values()):
        if _has_markers(value, slug):
            return value
    return None


def _dep_path_in(gen_dir, slug):
    module_name = slug.replace("-", "_")
    base = Path(gen_dir) / slug
    flat = base / (module_name + ".py")
    try:
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    except OSError:
        return None
    return None


def _start_points():
    starts = []
    for f in (getattr(migration_planner, "__file__", None), __file__):
        if not f:
            continue
        try:
            starts.append(Path(os.path.abspath(f)))
        except Exception:
            pass
        try:
            starts.append(Path(f).resolve())
        except Exception:
            pass
    try:
        starts.append(Path(os.getcwd()))
        starts.append(Path(os.getcwd()).resolve())
    except Exception:
        pass
    for entry in sys.path:
        if not entry:
            continue
        try:
            starts.append(Path(os.path.abspath(entry)))
        except Exception:
            pass
    seen = set()
    out = []
    for s in starts:
        if str(s) not in seen:
            seen.add(str(s))
            out.append(s)
    return out


def _find_dep_path(slug):
    starts = _start_points()
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen":
                found = _dep_path_in(p, slug)
                if found is not None:
                    return found
            candidate = p / "gen"
            try:
                if candidate.is_dir():
                    found = _dep_path_in(candidate, slug)
                    if found is not None:
                        return found
            except OSError:
                pass
            # A sibling component directory without a "gen" parent name.
            found = _dep_path_in(p, slug)
            if found is not None:
                return found
    # Bounded search for <something>/gen/<slug> below nearby ancestors.
    skip = {".git", "node_modules", "__pycache__", ".venv", "venv"}
    for start in starts:
        roots = [start] + list(start.parents)[:3]
        for root in roots:
            try:
                if not root.is_dir():
                    continue
            except OSError:
                continue
            stack = [(root, 0)]
            while stack:
                d, depth = stack.pop()
                try:
                    children = list(d.iterdir())
                except OSError:
                    continue
                for c in children:
                    try:
                        if not c.is_dir() or c.name in skip:
                            continue
                    except OSError:
                        continue
                    if c.name == "gen":
                        found = _dep_path_in(c, slug)
                        if found is not None:
                            return found
                    if depth < 3:
                        stack.append((c, depth + 1))
    return None


def _dep(slug):
    mod = _loaded_module(slug)
    if mod is not None:
        return mod
    path = _find_dep_path(slug)
    if path is None:
        pytest.fail("could not locate dependency " + repr(slug))
    return load_module(str(path), slug.replace("-", "_"))


def _column(name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta["physical_type"] = physical
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta,
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, foreign_keys, path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


@pytest.fixture
def setup():
    manifest_types = _dep("manifest-types")
    dialect_core = _dep("dialect-core")

    def cat_node(name, fks):
        return _node(
            "table.core." + name,
            "table",
            None,
            name,
            [_column("id", "integer", "INTEGER")],
            fks,
            None,
        )

    fk_old = {
        "name": "fk_old",
        "columns": ["id"],
        "ref_unique_id": "table.core.y",
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }
    catalog_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.y": cat_node("y", []),
            "table.core.z": cat_node("z", []),
            "table.core.orders": cat_node("orders", [fk_old]),
        },
    }

    def ent_node(name, columns):
        return _node(
            "entity.shop." + name,
            "entity",
            "shop",
            name,
            columns,
            [],
            "models/" + name + ".yml",
        )

    manifest_dict = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.y": ent_node(
                "y", [_column("id", "integer"), _column("note", "string")]
            ),
            "entity.shop.z": ent_node(
                "z", [_column("id", "integer"), _column("note", "string")]
            ),
            "entity.shop.orders": ent_node("orders", [_column("id", "integer")]),
        },
    }

    manifest = manifest_types.manifest_from_dict(manifest_dict)
    catalog = manifest_types.manifest_from_dict(catalog_dict)
    return manifest, catalog, dialect_core


def test_select_y_plans_only_add_column(setup):
    manifest, catalog, dialect_core = setup
    p = migration_planner.plan(
        manifest, catalog, dialect_core.BaseDialect(), select=["entity.shop.y"]
    )
    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "sql") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "add_column"
    assert field(step, "unique_id") == "entity.shop.y"
    assert field(step, "relation_key") == "core.y"
    assert "ADD COLUMN note" in field(step, "sql")
    assert "core.y" in field(step, "sql")

    warnings = list(field(p, "warnings"))
    assert not any(
        "drop_table changes are skipped when selecting" in w for w in warnings
    ), warnings

    enforcement = field(p, "enforcement")
    assert set(enforcement.keys()) == {"entity.shop.y"}


def test_select_orders_plans_only_fk_drop(setup):
    manifest, catalog, dialect_core = setup
    p = migration_planner.plan(
        manifest, catalog, dialect_core.BaseDialect(), select=["entity.shop.orders"]
    )
    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "sql") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "drop_constraint"
    assert "fk_old" in field(step, "description")
    assert field(step, "sql") == "ALTER TABLE core.orders DROP CONSTRAINT fk_old"