# hotdocs-criterion: sha256:18e98e1d2c944e99046367c851ac945f4ab9a65cc81b83be6098301bdbd0cb65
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(mt, name, type_, nullable=True, default=None, renamed_from=None, meta=None):
    return mt.Column(
        name=name,
        type=type_,
        nullable=nullable,
        default=default,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta=dict(meta or {}),
        renamed_from=renamed_from,
    )


def _node(mt, unique_id, resource_type, package, columns, original_file_path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def test_ac_diff_003_column_rename_add_drop():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    desired_cols = [
        _column(mt, "id", "bigint", nullable=False),
        _column(mt, "Email", "string", nullable=True, renamed_from="mail"),
        _column(mt, "note", "string", nullable=False, default=None),
        _column(mt, "status", "string", nullable=False, default="'new'"),
    ]
    entity = _node(mt, "entity.shop.t", "entity", "shop", desired_cols, "models/t.yml")
    manifest = _manifest(mt, "shop", [entity])

    catalog_cols = [
        _column(mt, "ID", "bigint", nullable=False, meta={"physical_type": "BIGINT"}),
        _column(mt, "mail", "string", nullable=True, meta={"physical_type": "VARCHAR"}),
        _column(mt, "legacy", "string", nullable=True, meta={"physical_type": "VARCHAR"}),
    ]
    table = _node(mt, "table.core.t", "table", None, catalog_cols, None)
    catalog = _manifest(mt, None, [table])

    dialect = dc.BaseDialect()
    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    kinds = sorted(field(c, "kind") for c in changes)
    assert kinds == sorted(["rename_column", "add_column", "add_column", "drop_column"]), kinds

    # Nothing for id
    for c in changes:
        col = field(c, "column")
        assert col is None or str(col).lower() != "id", c

    renames = [c for c in changes if field(c, "kind") == "rename_column"]
    assert len(renames) == 1
    rename = renames[0]
    detail = field(rename, "detail")
    assert detail["from"] == "mail"
    assert detail["to"] == "Email"
    assert field(rename, "classification") == "safe"

    adds = {field(c, "column"): c for c in changes if field(c, "kind") == "add_column"}
    assert set(adds) == {"note", "status"}, adds
    assert field(adds["note"], "detail")["requires_empty_table"] is True
    assert field(adds["status"], "detail")["requires_empty_table"] is False
    for c in adds.values():
        assert field(c, "classification") == "additive"

    drops = [c for c in changes if field(c, "kind") == "drop_column"]
    assert len(drops) == 1
    assert field(drops[0], "column") == "legacy"
    assert field(drops[0], "classification") == "destructive"