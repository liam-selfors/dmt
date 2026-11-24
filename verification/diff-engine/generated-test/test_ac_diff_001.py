# hotdocs-criterion: sha256:8c44f92355133c9b9516a9779b6c391d7e57b290fc77d61b7e297ec1392a5afd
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


def _make_identity_dialect(dc):
    class IdentityDuckdbDialect(dc.BaseDialect):
        def __init__(self):
            super().__init__(quoting=False)
            self.name = "duckdb"
            self.variant = None

        def quote_identifier(self, name):
            return name

        def render_type(self, type_text):
            return type_text

        def normalize_physical(self, text):
            return text

        def logical_type(self, physical):
            return physical

        def string_literal(self, value):
            return value

        def render_default(self, text):
            return text

        def normalize_default(self, raw):
            return raw

        def bind(self, manifest):
            self._bound = manifest
            return self

    return IdentityDuckdbDialect()


def _columns(mt, catalog):
    def meta(t):
        return {"physical_type": t} if catalog else {}
    return [
        mt.Column(name="customer_id", type="bigint", nullable=False, meta=meta("bigint")),
        mt.Column(name="full_name", type="string", nullable=True, meta=meta("string")),
    ]


def test_ac_diff_001_rename_table_and_create_table():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        database=None,
        schema="core",
        columns=_columns(mt, False),
        renamed_from="client",
        original_file_path="models/customer.yml",
    )
    orders = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)", nullable=True),
        ],
        original_file_path="models/orders.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )

    client = mt.Node(
        unique_id="table.core.client",
        resource_type="table",
        package=None,
        name="client",
        database=None,
        schema="core",
        columns=_columns(mt, True),
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={client.unique_id: client},
    )

    dialect = _make_identity_dialect(dc)
    modes = {customer.unique_id: {}, orders.unique_id: {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    summary = [
        (field(c, "kind"), field(c, "unique_id"), field(c, "relation_key"))
        for c in changes
    ]
    assert len(changes) == 2, summary

    renames = [c for c in changes if field(c, "kind") == "rename_table"]
    creates = [c for c in changes if field(c, "kind") == "create_table"]
    assert len(renames) == 1, summary
    assert len(creates) == 1, summary

    rename = renames[0]
    assert field(rename, "unique_id") == "entity.shop.customer"
    assert field(rename, "relation_key") == "core.customer"
    assert dict(field(rename, "detail")) == {"from": "client", "to": "customer"}
    assert field(rename, "classification") == "safe"

    create = creates[0]
    assert field(create, "unique_id") == "entity.shop.orders"
    assert field(create, "relation_key") == "core.orders"
    assert field(create, "classification") == "additive"

    customer_changes = [
        c for c in changes if field(c, "unique_id") == "entity.shop.customer"
    ]
    assert [field(c, "kind") for c in customer_changes] == ["rename_table"]
    assert all(field(c, "column") is None for c in customer_changes)