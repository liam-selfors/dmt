# hotdocs-criterion: sha256:9ffdafd7a5bcc744f60ace1d84f158cd86d0acab8d94c6d3721e3364d899f002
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


def _build():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    desired_columns = [
        mt.Column(name="id", type="bigint", nullable=True),
        mt.Column(name="Email", type="string", nullable=True, renamed_from="mail"),
        mt.Column(name="note", type="string", nullable=False, default=None),
        mt.Column(name="status", type="string", nullable=False, default="'new'"),
    ]
    entity = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=desired_columns,
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": entity},
    )

    catalog_columns = [
        mt.Column(name="ID", type="bigint", nullable=True),
        mt.Column(name="mail", type="string", nullable=True),
        mt.Column(name="legacy", type="string", nullable=True),
    ]
    table = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=catalog_columns,
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": table},
    )
    dialect = dc.BaseDialect()
    modes = {"entity.shop.t": {}}
    return manifest, catalog, dialect, modes


def test_ac_diff_003_column_matching_rename_add_drop():
    manifest, catalog, dialect, modes = _build()
    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    summary = sorted((field(c, "kind"), str(field(c, "column")).lower()) for c in changes
                     if field(c, "kind") != "rename_column")
    renames = [c for c in changes if field(c, "kind") == "rename_column"]

    # rename_column mail -> Email
    assert len(renames) == 1, changes
    r = renames[0]
    rd = field(r, "detail")
    assert field(rd, "from") == "mail"
    assert field(rd, "to") == "Email"
    assert field(r, "classification") == "safe"

    # add_column note / status, drop_column legacy, nothing else
    assert summary == [
        ("add_column", "note"),
        ("add_column", "status"),
        ("drop_column", "legacy"),
    ], changes
    assert len(changes) == 4, changes

    by_col = {str(field(c, "column")).lower(): c for c in changes
              if field(c, "kind") != "rename_column"}

    note = by_col["note"]
    assert field(field(note, "detail"), "requires_empty_table") is True
    assert field(note, "classification") == "additive"

    status = by_col["status"]
    assert field(field(status, "detail"), "requires_empty_table") is False
    assert field(status, "classification") == "additive"

    legacy = by_col["legacy"]
    assert field(legacy, "classification") == "destructive"

    # nothing for id
    for c in changes:
        assert str(field(c, "column")).lower() != "id", c