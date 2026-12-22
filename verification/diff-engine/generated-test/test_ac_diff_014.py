# hotdocs-criterion: sha256:b0c2d9a9c45a00e34cf0d2ecd6789694e5acebf2934418d0e98332e5e5694c15
import copy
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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    here = Path(diff_engine.__file__).resolve()
    out = []
    for parent in here.parents:
        base = parent / "gen" / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            out.append(flat)
        if pkg.is_file():
            out.append(pkg)
        if parent.name == "gen":
            base = parent / slug
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            if flat.is_file():
                out.append(flat)
            if pkg.is_file():
                out.append(pkg)
    return out


_DEPS = {}


def _dep(slug):
    if slug in _DEPS:
        return _DEPS[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _DEPS[slug] = existing
        return existing
    paths = _candidate_paths(slug)
    assert paths, "cannot locate dependency " + slug
    module = load_module(paths[0], module_name)
    _DEPS[slug] = module
    return module


def _metadata():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _col(name, type_text, physical=None, nullable=False):
    mt = _dep("manifest-types")
    meta = {} if physical is None else {"physical_type": physical}
    return mt.Column(
        name=name,
        type=type_text,
        nullable=nullable,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta=meta,
        renamed_from=None,
    )


def _node(unique_id, resource_type, package, name, columns, foreign_keys, path):
    mt = _dep("manifest-types")
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name=name,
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
        foreign_keys=foreign_keys,
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=path,
    )


def _fk(name, columns, ref, ref_cols, enforcement):
    mt = _dep("manifest-types")
    return mt.ForeignKey(
        name=name,
        columns=columns,
        ref_unique_id=ref,
        referenced_columns=ref_cols,
        on_delete="no_action",
        on_update="no_action",
        cardinality="many_to_one",
        optional=False,
        enforcement=enforcement,
    )


def _desired():
    mt = _dep("manifest-types")
    customer = _node(
        "entity.shop.customer", "entity", "shop", "customer",
        [_col("id", "bigint")], [], "models/customer.yml",
    )
    orders = _node(
        "entity.shop.orders", "entity", "shop", "orders",
        [_col("id", "bigint"), _col("customer_id", "bigint")],
        [_fk("fk_orders_customer", ["customer_id"], "entity.shop.customer", ["id"], "test")],
        "models/orders.yml",
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )


def _catalog():
    mt = _dep("manifest-types")
    customer = _node(
        "table.core.customer", "table", None, "customer",
        [_col("id", "bigint", "BIGINT")], [], None,
    )
    region = _node(
        "table.core.region", "table", None, "region",
        [_col("id", "bigint", "BIGINT")], [], None,
    )
    orders = _node(
        "table.core.orders", "table", None, "orders",
        [
            _col("id", "bigint", "BIGINT"),
            _col("customer_id", "bigint", "BIGINT"),
            _col("region_id", "bigint", "BIGINT", nullable=True),
        ],
        [
            _fk("orders_customer_id_fkey", ["customer_id"], "table.core.customer", ["id"], "auto"),
            _fk("stray_fk", ["region_id"], "table.core.region", ["id"], "auto"),
        ],
        None,
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "table.core.customer": customer,
            "table.core.region": region,
            "table.core.orders": orders,
        },
    )


def _dialect(drop_constraint):
    dc = _dep("dialect-core")
    dialect = dc.BaseDialect(quoting=False)
    caps = dialect.capabilities
    if isinstance(caps, dict):
        new_caps = copy.deepcopy(caps)
        new_caps["drop_constraint"] = drop_constraint
    else:
        new_caps = dataclasses.replace(caps, drop_constraint=drop_constraint)
    dialect.capabilities = new_caps
    return dialect


MODES = {
    "entity.shop.customer": {},
    "entity.shop.orders": {"fk_orders_customer": "test"},
}


def _changes(result, kind):
    return [c for c in field(result, "changes") if field(c, "kind") == kind]


def _names(changes):
    return [field(field(c, "detail"), "name") for c in changes]


def test_test_mode_fk_match_kept_when_drop_constraint_unsupported():
    result = diff_engine.diff(_desired(), _catalog(), _dialect(False), MODES)
    drops = _changes(result, "drop_constraint")
    assert len(drops) == 1
    assert _names(drops) == ["stray_fk"]
    assert _changes(result, "add_constraint") == []


def test_test_mode_fk_match_dropped_when_drop_constraint_supported():
    result = diff_engine.diff(_desired(), _catalog(), _dialect(True), MODES)
    drops = _changes(result, "drop_constraint")
    names = set(_names(drops))
    assert "orders_customer_id_fkey" in names
    assert "stray_fk" in names