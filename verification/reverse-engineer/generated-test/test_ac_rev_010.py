# hotdocs-criterion: sha256:ac8ae5c9f38eda80895f93abd7e9cc933c9b93d82a72a03c3931a8cc4380f5fc
import importlib.util
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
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


def _column(name):
    return {
        "name": name,
        "type": "bigint",
        "nullable": False,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(name, meta):
    return {
        "unique_id": "table.shop." + name,
        "resource_type": "table",
        "package": "shop",
        "name": name,
        "database": None,
        "schema": "shop",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": meta,
        "columns": [_column("id")],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _catalog():
    mt = _manifest_types()
    clash = ['shop."Orders"', "shop.orders"]
    nodes = {}
    for n in (
        _node("customer", {}),
        _node("Orders", {"case_clash": list(clash)}),
        _node("orders", {"case_clash": list(clash)}),
    ):
        nodes[n["unique_id"]] = n
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return mt.manifest_from_dict(d)


def test_ac_rev_010_case_clash_tables_skipped():
    catalog = _catalog()

    files = reverse_engineer.to_model_files(catalog)
    assert isinstance(files, dict)
    assert list(files.keys()) == ["shop/customer.yml"]

    skipped = reverse_engineer.skipped_tables(catalog)
    assert list(skipped) == [
        'tables shop."Orders", shop.orders differ only in case; '
        "dmt can't manage them, so neither was imported"
    ]