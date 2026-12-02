# hotdocs-criterion: sha256:d5b66012cac386106b31f81f5d85518d0b7b4c5bb2c01557e0a9009b7c75afdb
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


def _build_inputs():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    desired_cols = [
        mt.Column(name="id", type="bigint", nullable=False, default=None),
        mt.Column(name="Email", type="string", nullable=True, default=None,
                  renamed_from="mail"),
        mt.Column(name="note", type="string", nullable=False, default=None),
        mt.Column(name="status", type="string", nullable=False, default="'new'"),
    ]
    entity = mt.Node(
        unique_id="entity.shop.users",
        resource_type="entity",
        package="shop",
        name="users",
        schema="core",
        columns=desired_cols,
        original_file_path="models/users.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.users": entity},
    )

    catalog_cols = [
        mt.Column(name="ID", type="bigint", nullable=False, default=None,
                  meta={"physical_type": "BIGINT"}),
        mt.Column(name="mail", type="string", nullable=True, default=None,
                  meta={"physical_type": "VARCHAR"}),
        mt.Column(name="legacy", type="string", nullable=True, default=None,
                  meta={"physical_type": "VARCHAR"}),
    ]
    table = mt.Node(
        unique_id="table.core.users",
        resource_type="table",
        package=None,
        name="users",
        schema="core",
        columns=catalog_cols,
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.users": table},
    )
    dialect = dc.BaseDialect()
    modes = {"entity.shop.users": {}}
    return manifest, catalog, dialect, modes


COLUMN_KINDS = {
    "add_column",
    "drop_column",
    "rename_column",
    "alter_column_type",
    "alter_column_nullable",
    "alter_column_default",
    "alter_column_comment",
}


def test_ac_diff_003_column_matching_rename_add_drop():
    manifest, catalog, dialect, modes = _build_inputs()

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    col_changes = [c for c in changes if field(c, "kind") in COLUMN_KINDS]

    # nothing for id
    for c in changes:
        col = field(c, "column")
        assert not (isinstance(col, str) and col.lower() == "id"), c

    summary = sorted(
        (field(c, "kind"), (field(c, "column") or "").lower()) for c in col_changes
    )
    assert summary == sorted([
        ("rename_column", "email"),
        ("add_column", "note"),
        ("add_column", "status"),
        ("drop_column", "legacy"),
    ]), summary

    by_key = {(field(c, "kind"), (field(c, "column") or "").lower()): c
              for c in col_changes}

    rename = by_key[("rename_column", "email")]
    rdetail = field(rename, "detail")
    assert rdetail["from"] == "mail"
    assert rdetail["to"] == "Email"
    assert field(rename, "classification") == "safe"

    note = by_key[("add_column", "note")]
    assert field(note, "detail")["requires_empty_table"] is True
    assert field(note, "classification") == "additive"

    status = by_key[("add_column", "status")]
    assert field(status, "detail")["requires_empty_table"] is False
    assert field(status, "classification") == "additive"

    drop = by_key[("drop_column", "legacy")]
    assert field(drop, "classification") == "destructive"