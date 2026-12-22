# hotdocs-criterion: sha256:d23e064648e55af6949004d0a7d81ca06fcded6b5fd9c48e30b22afbff99d295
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
    return load_module(path, module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


COLUMN_KINDS = {
    "add_column",
    "drop_column",
    "rename_column",
    "alter_column_type",
    "alter_column_nullable",
    "alter_column_default",
    "alter_column_comment",
}


def _build():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    desired_cols = [
        mt.Column(name="id", type="bigint", nullable=True, default=None),
        mt.Column(name="Email", type="string", nullable=True, default=None,
                  renamed_from="mail"),
        mt.Column(name="note", type="string", nullable=False, default=None),
        mt.Column(name="status", type="string", nullable=False, default="'new'"),
    ]
    entity = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=desired_cols,
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": entity},
    )

    catalog_cols = [
        mt.Column(name="ID", type="bigint", nullable=True, default=None,
                  meta={"physical_type": "BIGINT"}),
        mt.Column(name="mail", type="string", nullable=True, default=None,
                  meta={"physical_type": "VARCHAR"}),
        mt.Column(name="legacy", type="string", nullable=True, default=None,
                  meta={"physical_type": "VARCHAR"}),
    ]
    table = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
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
        nodes={"table.core.orders": table},
    )
    dialect = dc.BaseDialect()
    return manifest, catalog, dialect


def test_ac_diff_003_column_matching_rename_add_drop():
    manifest, catalog, dialect = _build()
    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.orders": {}})

    changes = list(field(result, "changes"))
    col_changes = [c for c in changes if field(c, "kind") in COLUMN_KINDS]

    # Nothing for id (matched case-insensitively with ID).
    for c in col_changes:
        col = field(c, "column")
        assert col is None or col.lower() != "id", c

    # Rename mail -> Email
    renames = [c for c in col_changes if field(c, "kind") == "rename_column"]
    assert len(renames) == 1, col_changes
    r = renames[0]
    assert field(r, "classification") == "safe"
    rd = field(r, "detail")
    assert rd["from"] == "mail"
    assert rd["to"] == "Email"
    assert field(r, "unique_id") == "entity.shop.orders"

    # Adds
    adds = [c for c in col_changes if field(c, "kind") == "add_column"]
    adds_by_col = {field(c, "column").lower(): c for c in adds}
    assert sorted(adds_by_col) == ["note", "status"], col_changes
    assert len(adds) == 2
    note = adds_by_col["note"]
    status = adds_by_col["status"]
    assert field(note, "classification") == "additive"
    assert field(status, "classification") == "additive"
    assert field(note, "detail")["requires_empty_table"] is True
    assert field(status, "detail")["requires_empty_table"] is False

    # Drop legacy
    drops = [c for c in col_changes if field(c, "kind") == "drop_column"]
    assert len(drops) == 1, col_changes
    assert field(drops[0], "column").lower() == "legacy"
    assert field(drops[0], "classification") == "destructive"

    # Exactly these column changes and nothing else column-related
    kinds = sorted(field(c, "kind") for c in col_changes)
    assert kinds == ["add_column", "add_column", "drop_column", "rename_column"], col_changes

    # No column change refers to Email/mail other than the rename
    for c in col_changes:
        if field(c, "kind") != "rename_column":
            col = field(c, "column")
            assert col is None or col.lower() not in ("email", "mail"), c