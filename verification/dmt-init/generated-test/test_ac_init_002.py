# hotdocs-criterion: sha256:5603bb6d1641081da78a2b503523c0370b232266b53a1b120facbf2b861d4594
import re

import pytest

import dmt_init


EXPECTED_FILES = [
    ".gitignore",
    "README.md",
    "dmt_project.yml",
    "models/example.yml",
    "profiles.yml",
]

REF_CUSTOMER = re.compile(r"""ref\(\s*['"]customer['"]\s*\)""")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _named_items(container):
    """Yield (name, item) from either a list of named dicts or a name-keyed mapping."""
    if isinstance(container, dict):
        for key, item in container.items():
            if isinstance(item, dict) and "name" in item:
                yield item["name"], item
            else:
                yield key, item
    elif isinstance(container, list):
        for item in container:
            if isinstance(item, dict):
                yield item.get("name"), item


def _find(container, name):
    for item_name, item in _named_items(container):
        if item_name == name:
            return item
    return None


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(k)
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def _mentions_ref_customer(value):
    return any(REF_CUSTOMER.search(s) for s in _strings(value))


def _dicts(value):
    if isinstance(value, dict):
        yield value
        for v in value.values():
            yield from _dicts(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _dicts(v)


def test_ac_init_002_scaffold_creates_expected_files(tmp_path):
    yaml = pytest.importorskip("yaml")

    directory = tmp_path / "shop"
    result = dmt_init.scaffold("shop", str(directory))

    normalized = [str(p).replace("\\", "/") for p in result]
    assert normalized == EXPECTED_FILES

    for rel in EXPECTED_FILES:
        assert (directory / rel).is_file(), rel

    loaded = {}
    for rel in EXPECTED_FILES:
        if rel.endswith(".yml") or rel.endswith(".yaml"):
            text = (directory / rel).read_text(encoding="utf-8")
            loaded[rel] = yaml.safe_load(text)

    # dmt_project.yml
    project = loaded["dmt_project.yml"]
    assert isinstance(project, dict)
    assert project["name"] == "shop"
    assert project["config-version"] == 1

    # profiles.yml
    profiles = loaded["profiles.yml"]
    assert isinstance(profiles, dict)
    dev = profiles["shop"]["outputs"]["dev"]
    assert dev["type"] == "duckdb"
    assert dev["schema"] == "main"

    # models/example.yml
    model = loaded["models/example.yml"]
    assert isinstance(model, dict)
    entities = model["entities"]

    customer = _find(entities, "customer")
    orders = _find(entities, "orders")
    assert customer is not None, "customer entity not declared"
    assert orders is not None, "orders entity not declared"

    columns = orders.get("columns") if isinstance(orders, dict) else None
    assert columns is not None, "orders has no columns"
    customer_id = _find(columns, "customer_id")
    assert customer_id is not None, "orders.customer_id not declared"

    if _mentions_ref_customer(customer_id):
        return

    # Fall back to an entity-level foreign key mentioning customer_id and ref('customer').
    found = False
    for d in _dicts({k: v for k, v in orders.items() if k != "columns"}):
        strings = list(_strings(d))
        if any(s == "customer_id" or "customer_id" in s for s in strings) and any(
            REF_CUSTOMER.search(s) for s in strings
        ):
            found = True
            break
    assert found, "orders.customer_id does not reference ref('customer')"