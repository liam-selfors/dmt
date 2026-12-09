# hotdocs-criterion: sha256:7fc64da434241fc7ac839ed53e588d11e2256edc25ebc3e39bf7a0097816f962
"""AC-PLAN-013: select plans only the selected entities' changes (R-PLAN-006)."""

import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import migration_planner


DROP_TABLE_WARNING = "drop_table changes are skipped when selecting"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_roots():
    roots = []
    seen = set()

    def add(p):
        try:
            rp = Path(p).resolve()
        except Exception:
            return
        if rp not in seen:
            seen.add(rp)
            roots.append(rp)

    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        add(p)
    cwd = Path(os.getcwd()).resolve()
    add(cwd)
    for p in cwd.parents:
        add(p)
    for entry in sys.path:
        if entry:
            add(entry)
            try:
                for p in Path(entry).resolve().parents:
                    add(p)
            except Exception:
                pass
    return roots


def _find_dependency_file(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        bases = []
        if root.name == "gen":
            bases.append(root / slug)
        bases.append(root / "gen" / slug)
        bases.append(root / slug)
        for base in bases:
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _dependency(slug):
    module_name = slug.replace("-", "_")
    # 1. A module object the planner itself already holds.
    for value in vars(migration_planner).values():
        if isinstance(value, types.ModuleType) and getattr(value, "__name__", None) == module_name:
            return value
    # 2. A module already loaded under the dependency's name.
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    # 3. Locate the file on disk.
    path = _find_dependency_file(slug)
    if path is None:
        pytest.fail("could not locate dependency " + repr(slug))
    return load_module(str(path), module_name)


@pytest.fixture(scope="module")
def manifest_types():
    return _dependency("manifest-types")


@pytest.fixture(scope="module")
def dialect_core():
    return _dependency("dialect-core")


def _column(mt, name, type_text):
    return mt.Column(
        name=name,
        type=type_text,
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _entity(mt, name, columns):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt):
    nodes = {}
    for name in ("y", "z"):
        node = _entity(
            mt, name, [_column(mt, "id", "integer"), _column(mt, "note", "string")]
        )
        nodes[node.unique_id] = node
    orders = _entity(mt, "orders", [_column(mt, "id", "integer")])
    nodes[orders.unique_id] = orders
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _catalog(dc):
    tables = []
    columns = []
    for name in ("y", "z", "orders"):
        tables.append({"table_schema": "core", "table_name": name, "comment": None})
        columns.append(
            {
                "table_schema": "core",
                "table_name": name,
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "INTEGER",
                "is_nullable": "YES",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            }
        )
    rows = {
        "tables": tables,
        "columns": columns,
        "key_constraints": [],
        "foreign_keys": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "fk_old",
                "column_name": "id",
                "ordinal_position": 1,
                "ref_schema": "core",
                "ref_table": "y",
                "ref_column": "id",
                "on_delete": None,
                "on_update": None,
            }
        ],
        "checks": [],
        "indexes": [],
    }
    return dc.BaseDialect().build_catalog(rows)


def _plan(manifest_types, dialect_core, select):
    manifest = _manifest(manifest_types)
    catalog = _catalog(dialect_core)
    return migration_planner.plan(
        manifest, catalog, dialect_core.BaseDialect(), select=select
    )


def test_select_y_plans_only_its_add_column(manifest_types, dialect_core):
    p = _plan(manifest_types, dialect_core, ["entity.shop.y"])

    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "sql") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "add_column"
    assert field(step, "unique_id") == "entity.shop.y"
    assert field(step, "relation_key") == "core.y"
    assert "note" in field(step, "sql")
    assert "core.y" in field(step, "sql")
    reasons = list(field(step, "reasons"))
    assert any(field(r, "column") == "note" for r in reasons)

    warnings = list(field(p, "warnings"))
    assert not any(DROP_TABLE_WARNING in w for w in warnings), warnings

    enforcement = field(p, "enforcement")
    assert set(enforcement.keys()) == {"entity.shop.y"}


def test_select_orders_plans_only_the_fk_drop(manifest_types, dialect_core):
    p = _plan(manifest_types, dialect_core, ["entity.shop.orders"])

    steps = list(field(p, "steps"))
    assert len(steps) == 1, [field(s, "sql") for s in steps]
    step = steps[0]
    assert field(step, "kind") == "drop_constraint"
    assert "fk_old" in field(step, "description")
    assert field(step, "sql") == "ALTER TABLE core.orders DROP CONSTRAINT fk_old"