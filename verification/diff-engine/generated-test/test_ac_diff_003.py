# hotdocs-criterion: sha256:4782207ef6dc9acd9be387fd5ed2d34f95e0259e884862069a9db9247a25d274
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_, nullable=True, default=None, renamed_from=None, meta=None):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": default,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta or {},
        "renamed_from": renamed_from,
    }


def _node(unique_id, resource_type, package, name, columns, original_file_path):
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
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def test_ac_diff_003_column_matching_rename_add_drop():
    manifest_types = _load_dep("manifest-types")
    dialect_core = _load_dep("dialect-core")

    desired_cols = [
        _column("id", "integer", nullable=False),
        _column("Email", "string", nullable=True, renamed_from="mail"),
        _column("note", "string", nullable=False, default=None),
        _column("status", "string", nullable=False, default="'new'"),
    ]
    catalog_cols = [
        _column("ID", "integer", nullable=False, meta={"physical_type": "INTEGER"}),
        _column("mail", "string", nullable=True, meta={"physical_type": "VARCHAR"}),
        _column("legacy", "string", nullable=True, meta={"physical_type": "VARCHAR"}),
    ]

    uid = "entity.shop.t"
    manifest = manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {uid: _node(uid, "entity", "shop", "t", desired_cols, "models/t.yml")},
    })
    cat_uid = "table.core.t"
    catalog = manifest_types.manifest_from_dict({
        "metadata": manifest_types.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {cat_uid: _node(cat_uid, "table", None, "t", catalog_cols, None)},
    })

    dialect = dialect_core.BaseDialect()
    result = diff_engine.diff(manifest, catalog, dialect, {uid: {}})
    changes = list(field(result, "changes"))

    for c in changes:
        assert field(c, "kind") not in ("create_table", "drop_table", "rebuild_table", "rename_table"), changes

    column_kinds = {
        "add_column", "drop_column", "rename_column", "alter_column_type",
        "alter_column_nullable", "alter_column_default", "alter_column_comment",
    }
    col_changes = [c for c in changes if field(c, "kind") in column_kinds]

    renames = [c for c in col_changes if field(c, "kind") == "rename_column"]
    assert len(renames) == 1, col_changes
    r = renames[0]
    rd = field(r, "detail")
    assert str(rd["from"]).lower() == "mail"
    assert rd["to"] == "Email"
    assert str(field(r, "column")).lower() in ("email", "mail")
    assert field(r, "classification") == "safe"

    adds = {str(field(c, "column")).lower(): c for c in col_changes if field(c, "kind") == "add_column"}
    assert set(adds) == {"note", "status"}, col_changes
    assert field(adds["note"], "detail")["requires_empty_table"] is True
    assert field(adds["status"], "detail")["requires_empty_table"] is False
    assert field(adds["note"], "classification") == "additive"
    assert field(adds["status"], "classification") == "additive"

    drops = [c for c in col_changes if field(c, "kind") == "drop_column"]
    assert len(drops) == 1, col_changes
    assert str(field(drops[0], "column")).lower() == "legacy"
    assert field(drops[0], "classification") == "destructive"

    # nothing for id, and nothing else for the renamed column
    assert len(col_changes) == 4, col_changes
    for c in changes:
        col = field(c, "column")
        assert col is None or str(col).lower() != "id", c