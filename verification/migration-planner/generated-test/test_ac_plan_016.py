# hotdocs-criterion: sha256:d09e91d97e9c66556c87400baed605b4f007f5de0674a35a63d23a1b1aac0311
"""AC-PLAN-016: plan reports add_constraint_warning messages for add_constraint
changes on tables the catalog already holds, once per change, in step order."""

import importlib.util
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    seen = []
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen" and p not in seen:
            seen.append(p)
    for start in (here, Path(__file__).resolve(), Path.cwd().resolve()):
        for p in [start] + list(start.parents):
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dependency(slug):
    module_name = slug.replace("-", "_")
    path = None
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            path = flat
            break
        if pkg.is_file():
            path = pkg
            break
    assert path is not None, "cannot locate dependency " + slug
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


_CACHE = {}


def _deps():
    if not _CACHE:
        _CACHE["dialect_core"] = _dependency("dialect-core")
        _CACHE["manifest_types"] = _dependency("manifest-types")
    return _CACHE["dialect_core"], _CACHE["manifest_types"]


def _wary():
    dialect_core, _ = _deps()
    base = dialect_core.BaseDialect

    class Wary(base):
        name = "wary"

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "wary"

        def add_constraint_warning(self, n, kind, k, m):
            if kind == "check":
                return "unchecked " + field(k, "name")
            return None

    return Wary()


def _metadata():
    _, mt = _deps()
    return mt.new_metadata()


def _manifest(nodes, project_name="shop"):
    _, mt = _deps()
    return mt.manifest_from_dict(
        {
            "metadata": _metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "duckdb",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def _column(name, physical=False):
    return {
        "name": name,
        "type": "bigint",
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {"physical_type": "BIGINT"} if physical else {},
        "renamed_from": None,
    }


def _check(name, expression):
    return {"name": name, "expression": expression, "enforcement": "auto"}


def _node(unique_id, resource_type, package, name, columns, checks=None,
          unique_keys=None, original_file_path=None):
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
        "unique_keys": unique_keys or [],
        "foreign_keys": [],
        "checks": checks or [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _entity(name, columns, checks=None, unique_keys=None):
    return _node("entity.shop." + name, "entity", "shop", name, columns,
                 checks=checks, unique_keys=unique_keys,
                 original_file_path="models/" + name + ".yml")


def _catalog_t(checks=None):
    node = _node("table.core.t", "table", None, "t",
                 [_column("amount", physical=True)], checks=checks)
    return _manifest([node], project_name=None)


def _desired():
    t = _entity(
        "t",
        [_column("amount")],
        checks=[_check("ck_t_amount", "amount >= 0")],
        unique_keys=[{"name": "uq_t", "columns": ["amount"], "enforcement": "auto"}],
    )
    u = _entity("u", [_column("n")], checks=[_check("ck_u_n", "n > 0")])
    return _manifest([t, u])


def _warnings(p):
    return [str(w) for w in (field(p, "warnings") or [])]


def test_warning_only_for_add_constraint_on_existing_table():
    p = migration_planner.plan(_desired(), _catalog_t(), _wary())
    warnings = _warnings(p)
    assert warnings.count("unchecked ck_t_amount") == 1, warnings
    assert not any("ck_u_n" in w for w in warnings), warnings
    assert not any("uq_t" in w for w in warnings), warnings


def test_warning_for_check_replaced_by_drop_then_add():
    catalog = _catalog_t(checks=[_check("ck_t_amount", "amount > 0")])
    previous = _manifest(
        [_entity("t", [_column("amount")],
                 checks=[_check("ck_t_amount", "amount > 0")])]
    )
    p = migration_planner.plan(_desired(), catalog, _wary(), previous=previous)

    kinds = []
    for step in field(p, "steps"):
        reasons = field(step, "reasons") or []
        if any(field(r, "constraint") == "ck_t_amount" for r in reasons):
            kinds.append(field(step, "kind"))
    assert kinds == ["drop_constraint", "add_constraint"], kinds

    warnings = _warnings(p)
    assert warnings.count("unchecked ck_t_amount") == 1, warnings