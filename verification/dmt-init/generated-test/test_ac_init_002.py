# hotdocs-criterion: sha256:71b8ef74577c205366c619f513bd279cd3d2e22748c21007305a351288f4f0c5
import os

import pytest

import dmt_init


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            if isinstance(k, str):
                yield k
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def _named(collection, name):
    if isinstance(collection, dict):
        if name in collection:
            item = collection[name]
            return item if item is not None else {}
        return None
    for item in collection or []:
        if isinstance(item, dict) and item.get("name") == name:
            return item
    return None


def _ref_customer(text):
    compact = text.replace(" ", "").replace('"', "'")
    return "ref('customer')" in compact


def test_ac_init_002_scaffold_creates_expected_files(tmp_path):
    yaml = pytest.importorskip("yaml")

    target = tmp_path / "shop"
    result = dmt_init.scaffold("shop", str(target))

    returned = [str(p).replace(os.sep, "/").replace("\\", "/") for p in result]
    assert returned == [
        ".gitignore",
        "README.md",
        "dmt_project.yml",
        "models/example.yml",
        "profiles.yml",
    ]

    for rel in returned:
        assert (target / rel).is_file(), rel

    loaded = {}
    for rel in returned:
        if rel.endswith(".yml") or rel.endswith(".yaml"):
            with open(target / rel, "r", encoding="utf-8") as fh:
                loaded[rel] = yaml.safe_load(fh.read())

    project = loaded["dmt_project.yml"]
    assert project["name"] == "shop"
    assert project["config-version"] == 1

    profiles = loaded["profiles.yml"]
    dev = profiles["shop"]["outputs"]["dev"]
    assert dev["type"] == "duckdb"
    assert dev["schema"] == "main"

    example = loaded["models/example.yml"]
    entities = example["entities"]
    customer = _named(entities, "customer")
    orders = _named(entities, "orders")
    assert customer is not None, "customer entity not declared"
    assert orders is not None, "orders entity not declared"

    columns = orders.get("columns") if isinstance(orders, dict) else None
    assert columns is not None, "orders has no columns"
    customer_id = _named(columns, "customer_id")
    assert customer_id is not None, "orders.customer_id not declared"

    column_refs = any(_ref_customer(s) for s in _strings(customer_id))
    if not column_refs:
        # Fall back to an entity-level foreign key over customer_id.
        others = {k: v for k, v in orders.items() if k != "columns"}
        fk_found = False
        for s in _strings(others):
            if _ref_customer(s):
                fk_found = True
                break
        assert fk_found and any(
            s == "customer_id" for s in _strings(others)
        ), "orders.customer_id does not reference ref('customer')"