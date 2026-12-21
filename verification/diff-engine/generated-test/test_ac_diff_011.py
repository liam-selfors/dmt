# hotdocs-criterion: sha256:fd6f97f444f6ab6e45a8aaef2a7e207a161d4dfc3cb6311e4376e86fac5a2061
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
    return next(
        p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _node(unique_id, resource_type, columns, physical, package="shop", path="models/t.yml"):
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
        "physical": physical,
        "grants": [],
        "renamed_from": None,
        "original_file_path": path,
    }


def _column(name, type_text, physical_type=None):
    meta = {}
    if physical_type is not None:
        meta["physical_type"] = physical_type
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


def _manifest(mt, project_name, nodes):
    return mt.manifest_from_dict(
        {
            "metadata": mt.new_metadata(),
            "project_name": project_name,
            "target_name": "dev",
            "adapter_type": "snowflake",
            "defaults": {"enforcement": "auto", "strict_constraints": False},
            "nodes": {n["unique_id"]: n for n in nodes},
        }
    )


def test_ac_diff_011_physical_options_change_rebuilds_only():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    dialect = dc.BaseDialect()
    dialect.name = "snowflake"
    dialect.variant = None

    uid = "entity.shop.t"

    previous = _manifest(
        mt,
        "shop",
        [
            _node(
                uid,
                "entity",
                [_column("a", "integer"), _column("b", "string")],
                {"snowflake": {"cluster_by": ["a"]}},
            )
        ],
    )
    desired = _manifest(
        mt,
        "shop",
        [
            _node(
                uid,
                "entity",
                [_column("a", "bigint"), _column("b", "string")],
                {"snowflake": {"cluster_by": ["b"]}, "bigquery": {"x": 1}},
            )
        ],
    )
    catalog = _manifest(
        mt,
        None,
        [
            _node(
                "table.core.t",
                "table",
                [
                    _column("a", "integer", "INTEGER"),
                    _column("b", "string", "VARCHAR"),
                ],
                {},
                package=None,
                path=None,
            )
        ],
    )

    modes = {uid: {}}

    result = diff_engine.diff(desired, catalog, dialect, modes, previous=previous)

    changes = field(result, "changes")
    for_t = [
        c
        for c in changes
        if field(c, "unique_id") in (uid, "table.core.t")
        or field(c, "relation_key") == "core.t"
    ]
    assert len(for_t) == 1, [
        (field(c, "kind"), field(c, "unique_id")) for c in for_t
    ]
    change = for_t[0]
    assert field(change, "kind") == "rebuild_table"
    assert field(change, "classification") == "destructive"
    detail = field(change, "detail")
    assert field(detail, "reason") == "physical options changed"