# hotdocs-criterion: sha256:83adac989caa2c49deb2f9f657201c0a26622c2514b4ee6f25aadfd55413d707
import dataclasses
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


def _dependency(slug):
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


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _detail(change):
    detail = field(change, "detail")
    return detail if detail is not None else {}


def _has_key(detail, key):
    if isinstance(detail, dict):
        return key in detail
    return hasattr(detail, key)


def test_ac_diff_024_widened_value_lists_carry_widens():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    dialect = dc.BaseDialect()
    dialect.capabilities = dataclasses.replace(dialect.capabilities, constraint_names=False)
    assert dialect.capabilities.constraint_names is False

    entity = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[
            mt.Column(name="kind", type="string", accepted_values=["b", "a", "it's"]),
            mt.Column(name="lvl", type="integer", accepted_values=[1, 2, 3]),
        ],
        original_file_path="models/t.yml",
    )
    manifest = mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": entity},
    )

    table = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[
            mt.Column(name="kind", type="string", meta={"physical_type": "VARCHAR"}),
            mt.Column(name="lvl", type="integer", meta={"physical_type": "INTEGER"}),
        ],
        checks=[
            mt.Check(name="t_kind_check", expression="(kind IN ('a', 'it''s'))"),
            mt.Check(name="t_lvl_check", expression="(lvl IN (1, 2))"),
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": table},
    )

    entity_modes = {"ck_t_kind_values": "native", "ck_t_lvl_values": "native"}
    for check in dialect.accepted_value_checks(entity):
        entity_modes[field(check, "name")] = "native"
    modes = {"entity.shop.t": entity_modes}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    adds = {}
    for c in changes:
        if field(c, "kind") == "add_constraint":
            adds[field(c, "constraint")] = c
    assert "ck_t_kind_values" in adds, changes
    assert "ck_t_lvl_values" in adds, changes

    kind_detail = _detail(adds["ck_t_kind_values"])
    lvl_detail = _detail(adds["ck_t_lvl_values"])
    assert field(kind_detail, "widens") == "t_kind_check"
    assert field(lvl_detail, "widens") == "t_lvl_check"

    drops = {}
    for c in changes:
        if field(c, "kind") == "drop_constraint":
            drops[field(_detail(c), "name")] = c
    assert "t_kind_check" in drops, changes
    assert "t_lvl_check" in drops, changes
    for name in ("t_kind_check", "t_lvl_check"):
        assert not _has_key(_detail(drops[name]), "widens"), drops[name]