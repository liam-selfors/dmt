# hotdocs-criterion: sha256:f5f7f1afd4753c130b0f551723975978fcdc1ff86378645898bd19960bbc6876
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "manifest_types")


def _node_dict(unique_id, name, schema):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {"name": "id", "type": "bigint", "nullable": False, "default": None,
             "identity": False, "description": "", "classification": None,
             "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None},
        ],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/customer.yml",
    }


def _build_manifest(mt):
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "entity.shop.Customer": _node_dict("entity.shop.Customer", "Customer", "shop"),
        },
    }
    return mt.manifest_from_dict(d)


def test_ac_dcore_023_with_stored_names():
    mt = _manifest_types()
    m = _build_manifest(mt)

    d = dialect_core.BaseDialect()
    bound = d.bind(m)
    assert bound is d

    q = d.with_stored_names({"Customer", "Email"})

    # Base fold_identifier returns the name unchanged
    assert d.fold_identifier("Customer") == "Customer"

    # Same class
    assert type(q) is dialect_core.BaseDialect
    assert q is not d

    # Quoting behaviour of the copy
    assert q.quote_identifier("Customer") == "\"Customer\""
    assert q.quote_identifier("customer") == "customer"
    assert q.quote_identifier("select") == "\"select\""
    assert q.quote_identifier("Email") == "\"Email\""

    # Original unchanged
    assert d.quote_identifier("Customer") == "Customer"
    assert d.quote_identifier("Email") == "Email"

    # relation of a node with schema shop and name Customer
    nodes = field(m, "nodes")
    customer = nodes["entity.shop.Customer"]
    assert q.relation(customer) == "shop.\"Customer\""
    assert d.relation(customer) == "shop.Customer"

    # q's bound manifest is m: a foreign key whose target is in m resolves
    fk = mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id="entity.shop.Customer",
        referenced_columns=["id"],
    )
    body = q.constraint_body("foreign_key", fk)
    assert "REFERENCES shop.\"Customer\" (id)" in body
    assert body.startswith("FOREIGN KEY (customer_id)")