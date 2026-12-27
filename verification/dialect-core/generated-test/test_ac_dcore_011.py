# hotdocs-criterion: sha256:72ca469cb1097fcc54dc09cec6a9ff0b3fea94743d9052e308a816a96e1e7568
"""AC-DCORE-011: BaseDialect capabilities, foreign key bodies, column comments
and resolve_enforcement's default strictness (R-DCORE-005)."""

import dataclasses
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_MT_CACHE = {}


def _manifest_types():
    if "mt" in _MT_CACHE:
        return _MT_CACHE["mt"]
    mt = None
    try:
        roots = []
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                roots.append(p)
                break
        roots.append(Path.cwd() / "gen")
        for gen in roots:
            base = gen / "manifest-types"
            flat = base / "manifest_types.py"
            pkg = base / "manifest_types" / "__init__.py"
            path = flat if flat.is_file() else pkg
            if not path.is_file():
                continue
            existing = sys.modules.get("manifest_types")
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        mt = existing
                        break
                except OSError:
                    pass
            mt = load_module(str(path), "manifest_types")
            break
    except Exception:
        mt = None
    _MT_CACHE["mt"] = mt
    return mt


CAPS_JSON = {
    "dialect": "ansi",
    "modes": {"primary_key": ["native"], "unique": ["native"],
              "foreign_key": ["native"], "check": ["native"]},
    "defaults": {"primary_key": "native", "unique": "native",
                 "foreign_key": "native", "check": "native"},
    "inline": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
    "alter_add": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
    "fk_actions": True, "transactional_ddl": True, "indexes": True,
    "identity": True, "comments": True, "grants": True, "rename_column": True,
    "rename_table": True, "alter_type": True, "constraint_names": True,
    "drop_constraint": True, "index_blocks_alter": False, "not_valid": False,
    "max_identifier_length": 63,
}


def plain(value):
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def column_dict(name, type_="bigint", description=""):
    return {"name": name, "type": type_, "nullable": True, "default": None,
            "identity": False, "description": description, "classification": None,
            "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None}


def fk_dict(name, on_delete, on_update, enforcement="auto"):
    return {"name": name, "columns": ["customer_id"],
            "ref_unique_id": "entity.shop.customer", "referenced_columns": ["id"],
            "on_delete": on_delete, "on_update": on_update,
            "cardinality": "many_to_one", "optional": False, "enforcement": enforcement}


def node_dict(name, columns, description="", foreign_keys=None):
    return {"unique_id": "entity.shop." + name, "resource_type": "entity",
            "package": "shop", "name": name, "database": None, "schema": "core",
            "source_name": None, "description": description, "subject_area": None,
            "tags": [], "owner": None, "meta": {}, "columns": columns,
            "primary_key": None, "unique_keys": [], "foreign_keys": foreign_keys or [],
            "checks": [], "indexes": [], "physical": {}, "grants": [],
            "renamed_from": None, "original_file_path": "models/" + name + ".yml"}


def _ns_node(d):
    d = dict(d)
    d["columns"] = [SimpleNamespace(default_sql=False, default_printed=None, **c)
                    for c in d["columns"]]
    d["foreign_keys"] = [SimpleNamespace(**f) for f in d["foreign_keys"]]
    return SimpleNamespace(**d)


def build_manifest(orders_node):
    customer = node_dict("customer", [column_dict("id")])
    d = {"metadata": {"dmt_schema_version": 1, "dmt_version": "0.0.0",
                      "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
         "project_name": "shop", "target_name": "dev", "adapter_type": "duckdb",
         "defaults": {"enforcement": "auto", "strict_constraints": False},
         "nodes": {"entity.shop.customer": customer,
                   "entity.shop.orders": orders_node}}
    mt = _manifest_types()
    if mt is not None:
        return mt.manifest_from_dict(d)
    nodes = {k: _ns_node(v) for k, v in d["nodes"].items()}
    return SimpleNamespace(metadata=d["metadata"], project_name="shop",
                           target_name="dev", adapter_type="duckdb",
                           defaults=d["defaults"], nodes=nodes, api=None,
                           platform=None)


def nodes_of(m):
    return field(m, "nodes")


def orders_manifest(on_delete, on_update):
    return build_manifest(node_dict(
        "orders", [column_dict("customer_id")],
        foreign_keys=[fk_dict("fk_o_c", on_delete, on_update)]))


def first_fk(m):
    return field(nodes_of(m)["entity.shop.orders"], "foreign_keys")[0]


def test_capabilities_defaults():
    caps = dialect_core.Capabilities()
    for key, expected in CAPS_JSON.items():
        assert plain(field(caps, key)) == expected, key
    m = orders_manifest("set_null", "cascade")
    d = dialect_core.BaseDialect().bind(m)
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_bodies():
    m = orders_manifest("set_null", "cascade")
    m0 = orders_manifest("no_action", "no_action")
    d = dialect_core.BaseDialect().bind(m)
    fk = first_fk(m)
    plain_body = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    assert d.constraint_body("foreign_key", fk, mode="native") == (
        plain_body + " ON DELETE SET NULL ON UPDATE CASCADE")
    assert d.constraint_body("foreign_key", fk, mode="informational") == plain_body
    d0 = dialect_core.BaseDialect().bind(m0)
    assert d0.constraint_body("foreign_key", first_fk(m0)) == plain_body


def test_fk_actions_false_subclass():
    no_actions = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActions(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return no_actions

        @capabilities.setter
        def capabilities(self, value):
            pass

    m = orders_manifest("set_null", "cascade")
    d = NoActions().bind(m)
    assert d.constraint_body("foreign_key", first_fk(m), mode="native") == (
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id)")


def test_comment_column():
    empty = build_manifest(node_dict("orders", [column_dict("amount", "decimal(18,2)", "")]))
    d = dialect_core.BaseDialect().bind(empty)
    n = nodes_of(empty)["entity.shop.orders"]
    assert list(d.comment_column(n, field(n, "columns")[0])) == []

    net = build_manifest(node_dict("orders", [column_dict("amount", "decimal(18,2)", "Net")]))
    d2 = dialect_core.BaseDialect().bind(net)
    n2 = nodes_of(net)["entity.shop.orders"]
    assert list(d2.comment_column(n2, field(n2, "columns")[0])) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"]


def test_resolve_enforcement_strict_defaults_false():
    m = build_manifest(node_dict(
        "orders", [column_dict("customer_id")],
        foreign_keys=[fk_dict("fk_b", "no_action", "no_action", enforcement="native")]))
    node = nodes_of(m)["entity.shop.orders"]
    base = dialect_core.Capabilities()
    modes = {k: list(v) for k, v in plain(field(base, "modes")).items()}
    modes["foreign_key"] = ["informational"]
    defaults = dict(plain(field(base, "defaults")))
    defaults["foreign_key"] = "informational"
    caps = dataclasses.replace(base, modes=modes, defaults=defaults)
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors