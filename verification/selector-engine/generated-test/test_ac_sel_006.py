# hotdocs-criterion: sha256:c352c7b8fd3d56ebccba19d1dd695746276e4f1c537410d912fd9e7ba776939e
import importlib.util
import sys
from pathlib import Path

import selector_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(p for p in Path(selector_engine.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _column(name, type_="bigint", nullable=True):
    return {
        "name": name,
        "type": type_,
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, columns, description=""):
    return {
        "unique_id": "entity.shop." + name,
        "resource_type": "entity",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": description,
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest(mt, nodes):
    d = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n for n in nodes},
    }
    return mt.manifest_from_dict(d)


def test_ac_sel_006_state_modified_and_new():
    mt = _load_manifest_types()

    previous = _manifest(
        mt,
        [
            _node("customer", [_column("customer_id", nullable=False)]),
            _node("orders", [_column("order_id", nullable=False)]),
        ],
    )
    current = _manifest(
        mt,
        [
            _node("customer", [_column("customer_id", nullable=False)]),
            _node(
                "orders",
                [
                    _column("order_id", nullable=False),
                    _column("amount", type_="decimal(18,2)"),
                ],
                description="orders changed",
            ),
            _node("refund", [_column("refund_id", nullable=False)]),
        ],
    )

    modified = selector_engine.select(current, ["state:modified"], previous=previous)
    new = selector_engine.select(current, ["state:new"], previous=previous)

    assert list(modified) == ["entity.shop.orders", "entity.shop.refund"]
    assert list(new) == ["entity.shop.refund"]