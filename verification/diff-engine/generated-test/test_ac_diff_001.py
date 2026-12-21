# hotdocs-criterion: sha256:7e225e89e741d21d3c687f2c8542d5815e2885b77f8417df64429334a8dbad9c
import copy
import importlib.util
import os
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


def _candidate_gen_dirs():
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            for cand in (p, p / "gen"):
                if cand.name == "gen" and cand.is_dir() and cand not in seen:
                    seen.append(cand)
    return seen


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dependency_path(slug)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None:
            return existing
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


def _make_dialect(dialect_core):
    class FakeDuckDialect(dialect_core.BaseDialect):
        """duckdb-like fake: identity hooks, its own copy of the capabilities."""

        def __init__(self):
            super().__init__(quoting=False)
            self.name = "duckdb"
            self.variant = None
            own = copy.deepcopy(self.capabilities)
            own.dialect = "duckdb"
            self.capabilities = own

        def quote_identifier(self, name):
            return name

        def normalize_physical(self, text):
            return text

        def logical_type(self, physical):
            return physical

        def normalize_default(self, raw):
            return raw

        def render_type(self, type_text):
            return type_text

    return FakeDuckDialect()


def test_ac_diff_001_rename_table_and_create_table():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")

    shared_caps = dialect_core.BaseDialect().capabilities
    base_caps_before = copy.deepcopy(shared_caps)

    def columns():
        return [
            manifest_types.Column(name="id", type="bigint", nullable=False),
            manifest_types.Column(name="name", type="string(100)", nullable=True),
        ]

    def entity(name, cols, renamed_from=None):
        return manifest_types.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            database=None,
            schema="core",
            columns=cols,
            renamed_from=renamed_from,
            original_file_path="models/" + name + ".yml",
        )

    customer = entity("customer", columns(), renamed_from="client")
    orders = entity(
        "orders",
        [manifest_types.Column(name="order_id", type="bigint", nullable=False)],
    )
    manifest = manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )

    client = manifest_types.Node(
        unique_id="table.core.client",
        resource_type="table",
        package=None,
        name="client",
        database=None,
        schema="core",
        columns=columns(),
        original_file_path=None,
    )
    catalog = manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={client.unique_id: client},
    )

    dialect = _make_dialect(dialect_core)
    modes = {customer.unique_id: {}, orders.unique_id: {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    summary = sorted((field(c, "kind"), field(c, "unique_id")) for c in changes)
    assert summary == [
        ("create_table", "entity.shop.orders"),
        ("rename_table", "entity.shop.customer"),
    ], summary

    rename = next(c for c in changes if field(c, "kind") == "rename_table")
    assert dict(field(rename, "detail")) == {"from": "client", "to": "customer"}
    assert field(rename, "classification") == "safe"

    create = next(c for c in changes if field(c, "kind") == "create_table")
    assert field(create, "classification") == "additive"
    assert dict(field(create, "detail")) == {}

    customer_other_changes = [
        c for c in changes
        if field(c, "unique_id") == "entity.shop.customer"
        and field(c, "kind") != "rename_table"
    ]
    assert customer_other_changes == []

    # The test changed nothing shared by BaseDialect instances.
    assert shared_caps == base_caps_before
    assert dialect_core.BaseDialect().capabilities == base_caps_before
    assert dialect.capabilities is not shared_caps