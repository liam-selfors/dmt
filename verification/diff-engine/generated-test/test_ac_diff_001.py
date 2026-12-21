# hotdocs-criterion: sha256:8e23bf6d1aaebed178b56d77ecafc26061294f363d3b0cf5213d71c0041f633d
import copy
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    dirs = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            dirs.append(p)
            break
    cwd_gen = Path(os.getcwd()).resolve() / "gen"
    if cwd_gen.is_dir():
        dirs.insert(0, cwd_gen)
    for p in Path(__file__).resolve().parents:
        g = p / "gen"
        if g.is_dir() and g not in dirs:
            dirs.append(g)
    return dirs


def _dependency_path(slug):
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = _dependency_path(slug)
    return load_module(str(path), module_name)


def _make_fake_dialect(dialect_core):
    class FakeDuckDialect(dialect_core.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            # Own copy: never mutate the Capabilities shared by BaseDialect instances.
            self.capabilities = copy.deepcopy(self.capabilities)
            self.capabilities.dialect = "duckdb"

        def quote_identifier(self, name):
            return name

        def render_type(self, type_text):
            return type_text

        def normalize_physical(self, text):
            return text

        def logical_type(self, physical):
            return physical

        def string_literal(self, value):
            return value

        def render_default(self, text):
            return text

        def normalize_default(self, raw):
            return raw

    return FakeDuckDialect()


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _columns():
    return [
        {"name": "id", "type": "bigint", "nullable": False, "default": None,
         "identity": False, "description": "", "classification": None, "tags": [],
         "accepted_values": None, "meta": {}, "renamed_from": None},
        {"name": "full_name", "type": "string", "nullable": True, "default": None,
         "identity": False, "description": "", "classification": None, "tags": [],
         "accepted_values": None, "meta": {}, "renamed_from": None},
    ]


def _node(unique_id, resource_type, package, name, renamed_from=None, path=None):
    return {
        "unique_id": unique_id, "resource_type": resource_type, "package": package,
        "name": name, "database": None, "schema": "core", "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": _columns(), "primary_key": None, "unique_keys": [],
        "foreign_keys": [], "checks": [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": renamed_from, "original_file_path": path,
    }


def _manifest(manifest_types):
    return manifest_types.manifest_from_dict({
        "metadata": _metadata(),
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": _node("entity.shop.customer", "entity", "shop",
                                          "customer", renamed_from="client",
                                          path="models/customer.yml"),
            "entity.shop.orders": _node("entity.shop.orders", "entity", "shop",
                                        "orders", path="models/orders.yml"),
        },
    })


def _catalog(manifest_types):
    return manifest_types.manifest_from_dict({
        "metadata": _metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.client": _node("table.core.client", "table", None, "client"),
        },
    })


COLUMN_KINDS = {
    "add_column", "drop_column", "rename_column", "alter_column_type",
    "alter_column_nullable", "alter_column_default", "alter_column_comment",
}


def test_ac_diff_001_renamed_from_matches_old_table_and_unmatched_creates():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    base_caps_before = copy.deepcopy(dialect_core.BaseDialect().capabilities)

    dialect = _make_fake_dialect(dialect_core)
    modes = {"entity.shop.customer": {}, "entity.shop.orders": {}}

    result = diff_engine.diff(_manifest(manifest_types), _catalog(manifest_types),
                              dialect, modes)
    changes = list(field(result, "changes"))

    summary = sorted(
        (field(c, "kind"), field(c, "unique_id")) for c in changes
    )
    assert summary == [
        ("create_table", "entity.shop.orders"),
        ("rename_table", "entity.shop.customer"),
    ], summary

    rename = next(c for c in changes if field(c, "kind") == "rename_table")
    assert dict(field(rename, "detail")) == {"from": "client", "to": "customer"}

    create = next(c for c in changes if field(c, "kind") == "create_table")
    assert field(create, "relation_key") == "core.orders"

    customer_column_changes = [
        c for c in changes
        if field(c, "unique_id") == "entity.shop.customer"
        and field(c, "kind") in COLUMN_KINDS
    ]
    assert customer_column_changes == []

    # The test changed nothing on BaseDialect's shared capabilities.
    assert dialect_core.BaseDialect().capabilities == base_caps_before