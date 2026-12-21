# hotdocs-criterion: sha256:b87aaad2d9c839966f5825fba8a152c223fa9743d72d85bc57363ec5cdd88c9a
import importlib.util
import os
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


def find_gen():
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(os.getcwd()).resolve())
    starts.append(Path(__file__).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and (p / "manifest-types").is_dir():
                return p
            if (p / "gen" / "manifest-types").is_dir():
                return p / "gen"
    return None


def dependency(gen, slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if gen is None:
        if existing is not None:
            return existing
        raise RuntimeError("cannot locate dependency " + slug)
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0a1",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test-invocation",
    }


def column(name, type_text, *, nullable=True, default=None, renamed_from=None, meta=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": default,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta if meta is not None else {},
        "renamed_from": renamed_from,
    }


def node(unique_id, resource_type, package, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "customer",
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


def test_ac_diff_003_column_matching_rename_add_drop():
    gen = find_gen()
    repo_root = str(gen.parent) if gen is not None else None
    manifest_types = dependency(gen, "manifest-types")
    dialect_core = dependency(gen, "dialect-core")

    uid = "entity.shop.customer"
    desired_columns = [
        column("id", "bigint"),
        column("Email", "string", renamed_from="mail"),
        column("note", "string", nullable=False, default=None),
        column("status", "string", nullable=False, default="'new'"),
    ]
    desired = manifest_types.manifest_from_dict({
        "metadata": metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {uid: node(uid, "entity", "shop", desired_columns, "models/customer.yml")},
    })

    catalog_uid = "table.core.customer"
    catalog_columns = [
        column("ID", "bigint", meta={"physical_type": "BIGINT"}),
        column("mail", "string", meta={"physical_type": "VARCHAR"}),
        column("legacy", "string", meta={"physical_type": "VARCHAR"}),
    ]
    catalog = manifest_types.manifest_from_dict({
        "metadata": metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {catalog_uid: node(catalog_uid, "table", None, catalog_columns, None)},
    })

    dialect = dialect_core.BaseDialect()
    modes = {uid: {}}

    result = diff_engine.diff(desired, catalog, dialect, modes, previous=None, repo_root=repo_root)
    changes = list(field(result, "changes"))

    def col(change):
        value = field(change, "column")
        return value.lower() if isinstance(value, str) else value

    # Nothing for id.
    assert not [c for c in changes if col(c) == "id"], changes

    column_kinds = {"rename_column", "add_column", "drop_column", "alter_column_type",
                    "alter_column_nullable", "alter_column_default", "alter_column_comment"}
    column_changes = [c for c in changes if field(c, "kind") in column_kinds]
    observed = sorted((field(c, "kind"), col(c)) for c in column_changes)

    renames = [c for c in column_changes if field(c, "kind") == "rename_column"]
    assert len(renames) == 1, changes
    rename = renames[0]
    assert col(rename) in ("email", "mail")
    rdetail = field(rename, "detail")
    assert str(rdetail["from"]).lower() == "mail"
    assert rdetail["to"] == "Email"
    assert field(rename, "classification") == "safe"

    adds = {col(c): c for c in column_changes if field(c, "kind") == "add_column"}
    assert set(adds) == {"note", "status"}, changes
    assert field(adds["note"], "detail")["requires_empty_table"] is True
    assert field(adds["status"], "detail")["requires_empty_table"] is False
    assert field(adds["note"], "classification") == "additive"
    assert field(adds["status"], "classification") == "additive"

    drops = [c for c in column_changes if field(c, "kind") == "drop_column"]
    assert len(drops) == 1, changes
    assert col(drops[0]) == "legacy"
    assert field(drops[0], "classification") == "destructive"

    expected = sorted([
        ("rename_column", col(rename)),
        ("add_column", "note"),
        ("add_column", "status"),
        ("drop_column", "legacy"),
    ])
    assert observed == expected, changes

    # No table-level changes for a table that exists on both sides.
    table_kinds = {"create_table", "drop_table", "rename_table", "rebuild_table"}
    assert not [c for c in changes if field(c, "kind") in table_kinds], changes