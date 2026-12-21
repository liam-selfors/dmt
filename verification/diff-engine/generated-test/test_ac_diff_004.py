# hotdocs-criterion: sha256:6ebaf566430b7d3c921f4075369d5cebc22d4d85becdd3bd1b81a86a5a15f1a6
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
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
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


def _manifest(project_name, nodes):
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test-invocation",
        },
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }


def test_ac_diff_004_type_change_classification():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    class UpperDialect(dialect_core.BaseDialect):
        def render_type(self, type_text):
            return type_text.upper()

        def normalize_physical(self, text):
            out = " ".join(str(text).upper().split())
            for ch in ("(", ")", ","):
                out = out.replace(" " + ch, ch).replace(ch + " ", ch)
            return out

    dialect = UpperDialect()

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

    manifest = manifest_types.manifest_from_dict(_manifest("shop", [desired_node]))
    catalog = manifest_types.manifest_from_dict(_manifest(None, [catalog_node]))

    result = diff_engine.diff(
        manifest, catalog, dialect, {"entity.shop.orders": {}}
    )
    changes = list(field(result, "changes"))

    def column_changes(col):
        return [ch for ch in changes if field(ch, "column") == col]

    def type_change(col):
        found = [
            ch for ch in column_changes(col)
            if field(ch, "kind") == "alter_column_type"
        ]
        assert len(found) == 1, (col, changes)
        return found[0]

    a = type_change("a")
    assert field(a, "classification") == "safe"
    a_detail = field(a, "detail")
    assert a_detail["change"] == "widening"
    assert a_detail["from_type"] == "VARCHAR(20)"
    assert a_detail["to_type"] == "STRING(40)"
    assert field(a, "unique_id") == "entity.shop.orders"

    b = type_change("b")
    assert field(b, "classification") == "destructive"
    assert field(b, "detail")["change"] == "narrowing"

    assert column_changes("c") == [], changes

    d = type_change("d")
    assert field(d, "classification") == "destructive"
    assert field(d, "detail")["change"] == "incompatible"