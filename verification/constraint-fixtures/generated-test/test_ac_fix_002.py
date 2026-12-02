# hotdocs-criterion: sha256:2de4918d3e8e2c2f3c5fdeed363f0cd5177c5db57cd998d0b8315bb61d93f64a
import importlib.util
import sys
from pathlib import Path

import pytest

import constraint_fixtures


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(constraint_fixtures.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_text, nullable=True):
    return {
        "name": name, "type": type_text, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(unique_id, package, name, schema, columns, primary_key=None, foreign_keys=None):
    return {
        "unique_id": unique_id, "resource_type": "entity", "package": package,
        "name": name, "database": None, "schema": schema, "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys or [], "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _build_manifest():
    mt = _manifest_types()
    customer = _node(
        "entity.shop.customer", "shop", "customer", "core",
        [_column("id", "integer", False)],
        primary_key={"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
    )
    orders = _node(
        "entity.shop.orders", "shop", "orders", "core",
        [_column("id", "integer", False), _column("customer_id", "integer"),
         _column("amount", "integer")],
        primary_key={"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        foreign_keys=[{
            "name": "fk_orders_customer", "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": "no_action", "on_update": "no_action",
            "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
        }],
    )
    crm_customer = _node(
        "entity.crm_pkg.customer", "crm_pkg", "customer", "crm",
        [_column("id", "integer")],
    )
    d = {
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "test"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
            "entity.crm_pkg.customer": crm_customer,
        },
    }
    return mt.manifest_from_dict(d)


B_YML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: ok1\n"
    "    insert: {core.customer: [{id: 1}]}\n"
    "    expect: accepted\n"
    "  - name: \"bad name\"\n"
    "    insert: {core.customer: [{id: 1}]}\n"
    "    expect: accepted\n"
    "  - name: ok1\n"
    "    insert: {core.customer: [{id: 2}]}\n"
    "    expect: accepted\n"
    "  - name: f4\n"
    "    insert: {customer: [{id: 1}]}\n"
    "    expect: maybe\n"
    "  - name: f5\n"
    "    insert: {nowhere: [{id: 1}], core.orders: [{id: 1, colour: red, amount: [1]}]}\n"
    "    expect: caught\n"
    "  - name: f6\n"
    "    setup: [f7, ghost]\n"
    "    insert: {core.orders: [{id: 1}]}\n"
    "    expect: caught\n"
    "  - name: f7\n"
    "    setup: [f6]\n"
    "    insert: {core.orders: [{id: 2}]}\n"
    "    expect: caught\n"
    "  - name: f8\n"
    "    expect: caught\n"
)


def test_ac_fix_002_collects_every_problem(tmp_path):
    manifest = _build_manifest()
    fx = tmp_path / "fixtures"
    fx.mkdir()
    (fx / "a.yml").write_text("version: 2\nfixtures: []\nextra: 1")
    (fx / "b.yml").write_text(B_YML)
    (fx / "c.yml").write_text("fixtures: [1")

    with pytest.raises(constraint_fixtures.FixtureError) as excinfo:
        constraint_fixtures.load_fixtures(str(tmp_path), ["fixtures"], manifest)

    err = excinfo.value
    assert isinstance(err, ValueError)
    messages = list(field(err, "messages"))

    expected = [
        "fixtures/a.yml: version must be 1",
        "fixtures/a.yml: unknown key extra",
        "fixtures/b.yml: #2: invalid name bad name",
        "fixtures/b.yml: ok1: duplicate fixture name ok1",
        "fixtures/b.yml: f4: expect must be one of rejected, caught, rejected_or_caught, accepted",
        "fixtures/b.yml: f6: unknown setup fixture ghost",
        "fixtures/b.yml: f8: missing required key insert",
    ]
    for msg in expected:
        assert messages.count(msg) == 1, (msg, messages)

    cycle = [
        m for m in messages
        if m.startswith("fixtures/b.yml: f6: setup cycle f6 -> f7 -> f6")
        or m.startswith("fixtures/b.yml: f7: setup cycle f7 -> f6 -> f7")
    ]
    assert len(cycle) == 1, messages

    parse = [m for m in messages if m.startswith("fixtures/c.yml: does not parse: ")]
    assert len(parse) == 1, messages

    assert str(err) == "\n".join(messages)