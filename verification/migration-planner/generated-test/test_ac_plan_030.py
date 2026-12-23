# hotdocs-criterion: sha256:8e85e7a5f733e619a3b35b55116240de6e99f7f585b27e4593801e272c510498
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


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
        starts.append(Path(migration_planner.__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path(__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path(os.getcwd()).resolve() / "x")
    except Exception:
        pass
    for start in starts:
        for p in start.parents:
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
    raise AssertionError("cannot locate dependency " + slug)


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _deps():
    return _load_dep("manifest-types"), _load_dep("dialect-core")


def _make_lake(dialect_core):
    class Lake(dialect_core.BaseDialect):
        def alter_column_nullable(self, n, c):
            raise dialect_core.UnsupportedOperation("alter_column_nullable not supported")

    return Lake()


def _make_dx(dialect_core):
    base_caps = dialect_core.BaseDialect().capabilities
    new_caps = dataclasses.replace(base_caps, index_blocks_alter=True)

    class Dx(dialect_core.BaseDialect):
        pass

    dx = Dx()
    try:
        dx.capabilities = new_caps
    except AttributeError:
        Dx.capabilities = property(lambda self: new_caps)
    assert dx.capabilities.index_blocks_alter is True
    return dx


def _column(name, type_text, nullable, catalog=False):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {"physical_type": "INTEGER"} if catalog else {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, name, columns, primary_key=None,
          foreign_keys=None, indexes=None, renamed_from=None, file_path=None):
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
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys or [],
        "checks": [],
        "indexes": indexes or [],
        "physical": {},
        "grants": [],
        "renamed_from": renamed_from,
        "original_file_path": file_path,
    }


def _fk(ref):
    return {
        "name": "fk_old",
        "columns": ["parent_id"],
        "ref_unique_id": ref,
        "referenced_columns": ["id"],
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _ix():
    return {"name": "ix_t", "columns": ["id"], "unique": False}


def _pk():
    return {"name": "pk_parent", "columns": ["id"], "enforcement": "auto"}


def _catalog(manifest_types):
    nodes = {
        "table.core.parent": _node(
            "table.core.parent", "table", None, "parent",
            [_column("id", "integer", False, catalog=True)],
            primary_key=_pk(),
        ),
        "table.core.old_t": _node(
            "table.core.old_t", "table", None, "old_t",
            [_column("id", "integer", True, catalog=True),
             _column("parent_id", "integer", True, catalog=True)],
            foreign_keys=[_fk("table.core.parent")],
            indexes=[_ix()],
        ),
    }
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    })


def _manifest(manifest_types):
    nodes = {
        "entity.shop.parent": _node(
            "entity.shop.parent", "entity", "shop", "parent",
            [_column("id", "integer", False)],
            primary_key=_pk(),
            file_path="models/parent.yml",
        ),
        "entity.shop.t": _node(
            "entity.shop.t", "entity", "shop", "t",
            [_column("id", "integer", False),
             _column("parent_id", "integer", True)],
            foreign_keys=[_fk("entity.shop.parent")],
            indexes=[_ix()],
            renamed_from="old_t",
            file_path="models/t.yml",
        ),
    }
    return manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    })


def _tuple(step):
    return (
        field(step, "phase"),
        field(step, "kind"),
        field(step, "classification"),
        field(step, "unique_id"),
        field(step, "relation_key"),
        field(step, "description"),
    )


def test_ac_plan_030_lake_rebuild_drops_catalog_fk_first():
    manifest_types, dialect_core = _deps()
    p = migration_planner.plan(_manifest(manifest_types), _catalog(manifest_types),
                               _make_lake(dialect_core))
    steps = list(field(p, "steps"))
    assert steps, "expected a non-empty plan"
    first = steps[0]
    assert _tuple(first) == (
        "drop_constraint", "drop_constraint", "safe", "entity.shop.t",
        "core.old_t", "drop foreign_key fk_old on core.old_t",
    )
    assert list(field(first, "reasons")) == []
    rest = steps[1:]
    assert rest, "expected rebuild steps after the foreign key drop"
    for step in rest:
        assert field(step, "kind") == "rebuild_table", _tuple(step)
        assert field(step, "relation_key") == "core.t", _tuple(step)
    assert list(field(p, "warnings")) == [
        "rebuilding core.t: alter_column_nullable not supported on ansi"
    ]


def test_ac_plan_030_index_blocks_alter_index_steps():
    manifest_types, dialect_core = _deps()
    p = migration_planner.plan(_manifest(manifest_types), _catalog(manifest_types),
                               _make_dx(dialect_core))
    steps = list(field(p, "steps"))
    tuples = [_tuple(s) for s in steps]

    drop_t = ("drop_constraint", "drop_index", "safe", "entity.shop.t",
              "core.old_t", "drop index ix_t on core.old_t")
    add_t = ("index", "add_index", "safe", "entity.shop.t",
             "core.t", "create index ix_t on core.t")

    assert drop_t in tuples, tuples
    assert add_t in tuples, tuples
    for wanted in (drop_t, add_t):
        matching = [s for s in steps if _tuple(s) == wanted]
        assert any(list(field(s, "reasons")) == [] for s in matching), wanted