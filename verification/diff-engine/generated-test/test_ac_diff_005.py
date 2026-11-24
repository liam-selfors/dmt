# hotdocs-criterion: sha256:8df2e8d0c79d536bd5093aaa75ac050c14e3da76f86d9a1dd742da85dfad247e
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
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _column(name, type_text, nullable=True, default=None, identity=False,
            description="", meta=None):
    return {
        "name": name,
        "type": type_text,
        "nullable": nullable,
        "default": default,
        "identity": identity,
        "description": description,
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": meta if meta is not None else {},
        "renamed_from": None,
    }


def _node(unique_id, resource_type, package, description, columns, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": "t",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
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
        "nodes": {field(n, "unique_id") if not isinstance(n, dict) else n["unique_id"]: n
                  for n in nodes},
    })


def test_ac_diff_005_matched_column_and_table_differences():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    dialect = dc.BaseDialect()
    assert field(dialect.capabilities, "comments") is True

    desired_node = _node(
        "entity.shop.t", "entity", "shop", "T2",
        [
            _column("x", "string", nullable=False, default="'A'", description="X col"),
            _column("y", "integer", nullable=True, default=None, identity=True),
        ],
        "models/t.yml",
    )
    catalog_node = _node(
        "table.core.t", "table", None, "T",
        [
            _column("x", "string", nullable=True, default="'a'", description="",
                    meta={"physical_type": "VARCHAR"}),
            _column("y", "integer", nullable=True, default=None, identity=False,
                    meta={"physical_type": "INTEGER"}),
        ],
        None,
    )

    manifest = _manifest(mt, "shop", [desired_node])
    catalog = _manifest(mt, None, [catalog_node])
    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))
    kinds = [field(c, "kind") for c in changes]

    nullable_changes = [c for c in changes if field(c, "kind") == "alter_column_nullable"]
    assert len(nullable_changes) == 1, kinds
    nc = nullable_changes[0]
    assert field(nc, "column") == "x"
    assert field(field(nc, "detail"), "nullable") is False

    col_comments = [c for c in changes if field(c, "kind") == "alter_column_comment"]
    assert len(col_comments) == 1, kinds
    assert field(col_comments[0], "column") == "x"

    table_comments = [c for c in changes if field(c, "kind") == "alter_table_comment"]
    assert len(table_comments) == 1, kinds

    assert "alter_column_default" not in kinds, kinds

    assert any("cannot change identity of core.t.y" in w for w in warnings), warnings