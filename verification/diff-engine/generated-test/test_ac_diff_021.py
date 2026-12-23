# hotdocs-criterion: sha256:dceb83ef32346b36362a0fd8921dc88456187dbeea91a381ce4b7dd4f1bac765
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_dirs(slug):
    seen = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        for cand in (p / slug, p / "gen" / slug):
            if cand.is_dir() and cand not in seen:
                seen.append(cand)
    cwd_cand = Path.cwd() / "gen" / slug
    if cwd_cand.is_dir() and cwd_cand not in seen:
        seen.append(cwd_cand)
    return seen


def _dep(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    for base in _candidate_dirs(slug):
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
                return existing
        return load_module(str(path), module_name)
    raise AssertionError("dependency not found: " + slug)


def _make_dialect(dc):
    class FakeDuckDialect(dc.BaseDialect):
        def validate_physical(self, options):
            return []

    dialect = FakeDuckDialect(quoting=False)
    for attr, value in (("name", "duckdb"), ("variant", None)):
        try:
            setattr(dialect, attr, value)
        except Exception:
            try:
                setattr(FakeDuckDialect, attr, value)
            except Exception:
                pass
    return dialect


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _defaults():
    return {"enforcement": "auto", "strict_constraints": False}


def _entity(mt, physical):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)", nullable=True),
        ],
        primary_key=None,
        physical=physical,
        grants=[],
        renamed_from="was_orders",
        original_file_path="models/orders.yml",
    )


def _catalog_table(mt):
    return mt.Node(
        unique_id="table.core.was_orders",
        resource_type="table",
        package=None,
        name="was_orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False,
                      meta={"physical_type": "BIGINT"}),
            mt.Column(name="amount", type="decimal(10,2)", nullable=True,
                      meta={"physical_type": "DECIMAL(10,2)"}),
        ],
        primary_key=None,
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )


def _manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults=_defaults(),
        nodes=nodes,
    )


def test_ac_diff_021_renamed_entity_with_changed_physical_options_is_renamed_then_rebuilt():
    mt = _dep("manifest-types", "Manifest")
    dc = _dep("dialect-core", "BaseDialect")
    dialect = _make_dialect(dc)

    desired = _entity(mt, {"duckdb": {"option_a": "new"}})
    prev_node = _entity(mt, {"duckdb": {"option_a": "old"}})

    manifest = _manifest(mt, {"entity.shop.orders": desired})
    previous = _manifest(mt, {"entity.shop.orders": prev_node})
    catalog = _manifest(mt, {"table.core.was_orders": _catalog_table(mt)}, project_name=None)

    modes = {"entity.shop.orders": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)

    changes = list(field(result, "changes"))
    kinds = [field(c, "kind") for c in changes]
    assert kinds == ["rename_table", "rebuild_table"], kinds

    rename, rebuild = changes
    assert dict(field(rename, "detail")) == {"from": "was_orders", "to": "orders"}
    assert dict(field(rebuild, "detail")) == {"reason": "physical options changed"}

    assert list(field(result, "unmanaged")) == []