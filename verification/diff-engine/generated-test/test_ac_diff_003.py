# hotdocs-criterion: sha256:8f1f140c9ec26b467626f11a80e95b4ae853b7b02207927c2629cb062b4ba85e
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
        "meta": meta if meta is not None else {},
        "renamed_from": renamed_from,
    }


def _node(unique_id, resource_type, package, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "customers",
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


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict({
        "metadata": mt.new_metadata(),
        "project_name": project_name,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    })


def test_ac_diff_003_column_matching_rename_add_drop():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    entity_id = "entity.shop.customers"
    desired_cols = [
        _column("id", "bigint"),
        _column("Email", "string", renamed_from="mail"),
        _column("note", "string", nullable=False, default=None),
        _column("status", "string", nullable=False, default="'new'"),
    ]
    manifest = _manifest(mt, "shop", {
        entity_id: _node(entity_id, "entity", "shop", desired_cols, "models/customers.yml"),
    })

    table_id = "table.core.customers"
    catalog_cols = [
        _column("ID", "bigint", meta={"physical_type": "BIGINT"}),
        _column("mail", "string", meta={"physical_type": "VARCHAR"}),
        _column("legacy", "string", meta={"physical_type": "VARCHAR"}),
    ]
    catalog = _manifest(mt, None, {
        table_id: _node(table_id, "table", None, catalog_cols, None),
    })

    dialect = dc.BaseDialect()
    result = diff_engine.diff(manifest, catalog, dialect, {entity_id: {}})

    changes = list(field(result, "changes"))
    kinds = sorted(field(c, "kind") for c in changes)
    assert kinds == sorted(["rename_column", "add_column", "add_column", "drop_column"]), [
        (field(c, "kind"), field(c, "column")) for c in changes
    ]

    renames = [c for c in changes if field(c, "kind") == "rename_column"]
    assert len(renames) == 1
    r = renames[0]
    assert field(r, "classification") == "safe"
    rd = field(r, "detail")
    assert rd["from"] == "mail"
    assert rd["to"] == "Email"

    adds = {field(c, "column"): c for c in changes if field(c, "kind") == "add_column"}
    assert set(adds) == {"note", "status"}
    assert field(adds["note"], "classification") == "additive"
    assert field(adds["note"], "detail")["requires_empty_table"] is True
    assert field(adds["status"], "classification") == "additive"
    assert field(adds["status"], "detail")["requires_empty_table"] is False

    drops = [c for c in changes if field(c, "kind") == "drop_column"]
    assert len(drops) == 1
    assert str(field(drops[0], "column")).lower() == "legacy"
    assert field(drops[0], "classification") == "destructive"

    for c in changes:
        col = field(c, "column")
        assert col is None or str(col).lower() != "id"