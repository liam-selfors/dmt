# hotdocs-criterion: sha256:661f8619ec8797144f02be9a9a14071f6b2b93a8beedab2cfefb77251d6cf8e4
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


def _load_dependency(slug):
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


def _node(unique_id, resource_type, package, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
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
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }


def _make_dialect():
    dialect_core = _load_dependency("dialect-core")

    class UpperDialect(dialect_core.BaseDialect):
        def render_type(self, type_text):
            return type_text.upper()

    return UpperDialect()


def test_ac_diff_004_type_changes_classified_by_type_system():
    manifest_types = _load_dependency("manifest-types")
    dialect = _make_dialect()

    desired = _manifest(
        "shop",
        {
            "entity.shop.t": _node(
                "entity.shop.t",
                "entity",
                "shop",
                [
                    _column("a", "string(40)"),
                    _column("b", "decimal(8,2)"),
                    _column("c", "integer"),
                    _column("d", "integer"),
                ],
                "models/t.yml",
            )
        },
    )
    catalog = _manifest(
        None,
        {
            "table.core.t": _node(
                "table.core.t",
                "table",
                None,
                [
                    _column("a", "string(20)", "VARCHAR(20)"),
                    _column("b", "decimal(10,2)", "DECIMAL(10,2)"),
                    _column("c", "integer", "INTEGER"),
                    _column("d", "weird", "WEIRD"),
                ],
                None,
            )
        },
    )

    manifest = manifest_types.manifest_from_dict(desired)
    catalog_manifest = manifest_types.manifest_from_dict(catalog)

    result = diff_engine.diff(manifest, catalog_manifest, dialect, {"entity.shop.t": {}})
    changes = list(field(result, "changes"))

    def column_changes(col):
        return [ch for ch in changes if field(ch, "column") == col]

    # a: widening -> safe alter_column_type
    a = [ch for ch in column_changes("a") if field(ch, "kind") == "alter_column_type"]
    assert len(a) == 1, changes
    assert field(a[0], "classification") == "safe"
    a_detail = field(a[0], "detail")
    assert field(a_detail, "change") == "widening"
    assert field(a_detail, "from_type") == "VARCHAR(20)"
    assert field(a_detail, "to_type") == "STRING(40)"

    # b: narrowing -> destructive
    b = [ch for ch in column_changes("b") if field(ch, "kind") == "alter_column_type"]
    assert len(b) == 1, changes
    assert field(b[0], "classification") == "destructive"
    b_detail = field(b[0], "detail")
    assert field(b_detail, "change") == "narrowing"
    assert field(b_detail, "from_type") == "DECIMAL(10,2)"
    assert field(b_detail, "to_type") == "DECIMAL(8,2)"

    # c: identical physical text -> nothing
    assert column_changes("c") == [], changes

    # d: unparsable catalog type -> destructive incompatible
    d = [ch for ch in column_changes("d") if field(ch, "kind") == "alter_column_type"]
    assert len(d) == 1, changes
    assert field(d[0], "classification") == "destructive"
    d_detail = field(d[0], "detail")
    assert field(d_detail, "change") == "incompatible"
    assert field(d_detail, "from_type") == "WEIRD"
    assert field(d_detail, "to_type") == "INTEGER"