# hotdocs-criterion: sha256:82355ce149852cebeb1415a56e984eb55caceb09ebb41cfaec13ef697ad0442c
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


def _gen_dirs():
    dirs = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen" and p not in dirs:
                dirs.append(p)
    except Exception:
        pass
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir() and cwd_gen.resolve() not in dirs:
        dirs.append(cwd_gen.resolve())
    return dirs


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    paths = []
    for gen in _gen_dirs():
        for s in (slug, "comp-" + slug):
            base = gen / s
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            if flat.is_file():
                paths.append(flat.resolve())
            if pkg.is_file():
                paths.append(pkg.resolve())
    return paths, module_name


def _dep(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    paths, module_name = _candidate_paths(slug)
    assert paths, "could not locate dependency " + slug
    return load_module(str(paths[0]), module_name)


def _manifest_types():
    return _dep("manifest-types", "manifest_from_dict")


def _dialect_core():
    return _dep("dialect-core", "BaseDialect")


def _column(name, type_text, physical=None):
    meta = {}
    if physical is not None:
        meta = {"physical_type": physical}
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


def _fk(name, columns, ref_unique_id, referenced_columns):
    return {
        "name": name,
        "columns": list(columns),
        "ref_unique_id": ref_unique_id,
        "referenced_columns": list(referenced_columns),
        "on_delete": "no_action",
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _node(unique_id, resource_type, package, name, schema, source_name,
          columns, foreign_keys, original_file_path):
    return {
        "unique_id": unique_id,
        "resource_type": resource_type,
        "package": package,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": source_name,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": original_file_path,
    }


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _desired_manifest():
    mt = _manifest_types()
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders", "core", None,
        [_column("customer_id", "bigint")],
        [_fk("fk_orders_r", ["customer_id"], "source.shop.raw.customer", ["id"])],
        "models/orders.yml",
    )
    customer = _node(
        "source.shop.raw.customer", "source", "shop", "customer", "raw", "raw",
        [_column("id", "bigint")],
        [],
        "models/sources.yml",
    )
    d = {
        "metadata": _metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.orders": orders,
            "source.shop.raw.customer": customer,
        },
    }
    return mt.manifest_from_dict(d)


def _catalog(ref_unique_id):
    mt = _manifest_types()
    orders = _node(
        "table.core.orders", "table", None, "orders", "core", None,
        [_column("customer_id", "bigint", "BIGINT")],
        [_fk("fk_orders_r", ["CUSTOMER_ID"], ref_unique_id, ["ID"])],
        None,
    )
    d = {
        "metadata": _metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.orders": orders},
    }
    return mt.manifest_from_dict(d)


def _modes():
    return {"entity.shop.orders": {"fk_orders_r": "native"}}


def test_fk_to_source_matches_catalog_ref_without_table_prefix():
    result = diff_engine.diff(
        _desired_manifest(),
        _catalog("table.raw.customer"),
        _dialect_core().BaseDialect(),
        _modes(),
    )
    changes = list(field(result, "changes"))
    assert changes == [], [
        (field(c, "kind"), field(c, "constraint"), field(c, "message")) for c in changes
    ]


def test_fk_with_different_catalog_ref_is_dropped_and_readded():
    result = diff_engine.diff(
        _desired_manifest(),
        _catalog("table.raw.client"),
        _dialect_core().BaseDialect(),
        _modes(),
    )
    changes = list(field(result, "changes"))
    described = [(field(c, "kind"), field(c, "constraint")) for c in changes]
    assert len(changes) == 2, described
    kinds = sorted(field(c, "kind") for c in changes)
    assert kinds == ["add_constraint", "drop_constraint"], described
    for c in changes:
        assert str(field(c, "constraint")).lower() == "fk_orders_r", described
        detail = field(c, "detail")
        if field(c, "kind") == "drop_constraint":
            assert str(field(detail, "name")).lower() == "fk_orders_r"
        else:
            assert field(detail, "mode") == "native"