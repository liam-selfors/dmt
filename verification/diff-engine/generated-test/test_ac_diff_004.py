# hotdocs-criterion: sha256:0952dc441be8af70f723e40ea761fa8f21b899c168aee16fb8880289230ea6f4
"""AC-DIFF-004: matched column types are compared as normalized physical text
and classified by type-system's classify_change.

Given a fake dialect rendering types as upper case text, catalog column types
string(20) (physical VARCHAR(20)) for a, decimal(10,2) for b, integer for c
and "weird" (unparsable logical, physical WEIRD) for d, and desired
a string(40), b decimal(8,2), c integer, d integer
When diff is called
Then a gives alter_column_type safe with change widening, b destructive
narrowing, c nothing, d destructive incompatible
"""

import importlib.util
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, meta=None):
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
        "meta": dict(meta or {}),
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "orders",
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
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _manifest_dict(mt, project_name, nodes):
    return {
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {field(n, "unique_id") if not isinstance(n, dict) else n["unique_id"]: n for n in nodes},
    }


def _make_dialect():
    dialect_core = _load_dependency("dialect-core")

    class UpperDialect(dialect_core.BaseDialect):
        def render_type(self, type_text):
            return str(type_text).upper()

        def normalize_physical(self, text):
            out = " ".join(str(text).upper().split())
            for ch in ("(", ")", ","):
                out = out.replace(" " + ch, ch).replace(ch + " ", ch)
            return out

    return UpperDialect()


def _type_changes_for(changes, column):
    return [
        c
        for c in changes
        if field(c, "kind") == "alter_column_type" and field(c, "column") == column
    ]


def test_ac_diff_004_type_changes_classified_by_type_system():
    mt = _load_dependency("manifest-types")
    dialect = _make_dialect()

    desired_node = _node(
        "entity.shop.orders",
        "entity",
        "shop",
        [
            _column("a", "string(40)"),
            _column("b", "decimal(8,2)"),
            _column("c", "integer"),
            _column("d", "integer"),
        ],
        "models/orders.yml",
    )
    catalog_node = _node(
        "table.core.orders",
        "table",
        None,
        [
            _column("a", "string(20)", {"physical_type": "VARCHAR(20)"}),
            _column("b", "decimal(10,2)"),
            _column("c", "integer"),
            _column("d", "weird", {"physical_type": "WEIRD"}),
        ],
        None,
    )

    manifest = mt.manifest_from_dict(_manifest_dict(mt, "shop", [desired_node]))
    catalog = mt.manifest_from_dict(_manifest_dict(mt, None, [catalog_node]))

    result = diff_engine.diff(
        manifest, catalog, dialect, {"entity.shop.orders": {}}
    )
    changes = list(field(result, "changes"))

    a = _type_changes_for(changes, "a")
    assert len(a) == 1, changes
    assert field(a[0], "classification") == "safe"
    assert field(a[0], "detail")["change"] == "widening"

    b = _type_changes_for(changes, "b")
    assert len(b) == 1, changes
    assert field(b[0], "classification") == "destructive"
    assert field(b[0], "detail")["change"] == "narrowing"

    c = _type_changes_for(changes, "c")
    assert c == [], changes

    d = _type_changes_for(changes, "d")
    assert len(d) == 1, changes
    assert field(d[0], "classification") == "destructive"
    assert field(d[0], "detail")["change"] == "incompatible"