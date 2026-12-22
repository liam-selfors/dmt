# hotdocs-criterion: sha256:46eed7dbd8716aa17c30a39a6da293c137111c284f261c7f6179d6c89905b99b
import copy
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


def _candidate_gen_dirs():
    dirs = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            dirs.append(p)
        sibling = p / "gen"
        if sibling.is_dir():
            dirs.append(sibling)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def _dep_path(slug):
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = _dep_path(slug)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None:
            return existing
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


def _make_dialect_class(dc):
    class FakeDuckDialect(dc.BaseDialect):
        """duckdb-like fake: identity hooks, its own copy of the capabilities."""

        @property
        def capabilities(self):
            own = self.__dict__.get("_fake_own_caps")
            if own is None:
                own = copy.deepcopy(dc.BaseDialect(quoting=False).capabilities)
                try:
                    own.dialect = "duckdb"
                except Exception:
                    pass
                self.__dict__["_fake_own_caps"] = own
            return own

        @capabilities.setter
        def capabilities(self, value):
            own = copy.deepcopy(value)
            try:
                own.dialect = "duckdb"
            except Exception:
                pass
            self.__dict__["_fake_own_caps"] = own

        def __init__(self):
            super().__init__(quoting=False)
            for attr, val in (("name", "duckdb"), ("variant", None)):
                try:
                    setattr(self, attr, val)
                except Exception:
                    pass

        def quote_identifier(self, name):
            return name

        def render_type(self, type_text):
            return type_text

        def normalize_physical(self, text):
            return text

        def logical_type(self, physical):
            return physical

        def normalize_default(self, raw):
            return raw

        def render_default(self, text):
            return text

        def string_literal(self, value):
            return value

    return FakeDuckDialect


def test_ac_diff_001_rename_and_create():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    FakeDuckDialect = _make_dialect_class(dc)

    base_caps_before = copy.deepcopy(dc.BaseDialect(quoting=False).capabilities)

    def columns():
        return [
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="customer_name", type="string(100)", nullable=True),
        ]

    def entity(name, renamed_from, cols):
        return mt.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            schema="core",
            columns=cols,
            renamed_from=renamed_from,
            original_file_path="models/" + name + ".yml",
        )

    customer = entity("customer", "client", columns())
    orders = entity(
        "orders", None, [mt.Column(name="order_id", type="bigint", nullable=False)]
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
        schema="core",
        columns=columns(),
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

    dialect = FakeDuckDialect()
    modes = {customer.unique_id: {}, orders.unique_id: {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    summary = sorted((field(c, "kind"), field(c, "unique_id")) for c in changes)
    assert summary == [
        ("create_table", "entity.shop.orders"),
        ("rename_table", "entity.shop.customer"),
    ], summary

    rename = next(c for c in changes if field(c, "kind") == "rename_table")
    assert field(rename, "relation_key") in ("core.customer", "core.client")
    assert dict(field(rename, "detail")) == {"from": "client", "to": "customer"}
    assert field(rename, "classification") == "safe"

    create = next(c for c in changes if field(c, "kind") == "create_table")
    assert field(create, "relation_key") == "core.orders"
    assert field(create, "classification") == "additive"
    assert dict(field(create, "detail")) == {}

    column_changes = [
        c for c in changes
        if field(c, "unique_id") == "entity.shop.customer"
        and field(c, "kind") != "rename_table"
    ]
    assert column_changes == []

    # The test changed nothing on BaseDialect's shared capabilities.
    assert dc.BaseDialect(quoting=False).capabilities == base_caps_before