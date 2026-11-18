# hotdocs-criterion: sha256:cfa6057f74339f7eeee5759c3987c2f04b9423c0eb117e2c01c9663fc416ae18
import re
from pathlib import Path

import yaml

import dmt_init


EXPECTED = [
    ".gitignore",
    "README.md",
    "dmt_project.yml",
    "models/example.yml",
    "profiles.yml",
]


def _norm(p):
    return str(p).replace("\\", "/")


def _named(container, name):
    """Find a named item in either a mapping keyed by name or a list of
    mappings carrying a `name` key."""
    if isinstance(container, dict):
        if name in container:
            return container[name]
        for value in container.values():
            if isinstance(value, dict) and value.get("name") == name:
                return value
        return None
    if isinstance(container, list):
        for item in container:
            if isinstance(item, dict) and item.get("name") == name:
                return item
            if isinstance(item, dict) and len(item) == 1 and name in item:
                return item[name]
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


REF_CUSTOMER = re.compile(r"""ref\(\s*['"]customer['"]\s*\)""")


def test_ac_init_002_scaffold_creates_expected_files(tmp_path):
    target = tmp_path / "shop"
    assert not target.exists()

    result = dmt_init.scaffold("shop", str(target))

    assert [_norm(p) for p in result] == EXPECTED
    assert target.is_dir()
    for rel in EXPECTED:
        assert (target / rel).is_file(), rel

    loaded = {}
    for rel in EXPECTED:
        if rel.endswith(".yml") or rel.endswith(".yaml"):
            text = (target / rel).read_text(encoding="utf-8")
            loaded[rel] = yaml.safe_load(text)

    project = loaded["dmt_project.yml"]
    assert isinstance(project, dict)
    assert project["name"] == "shop"
    assert project["config-version"] == 1

    profiles = loaded["profiles.yml"]
    assert isinstance(profiles, dict)
    dev = profiles["shop"]["outputs"]["dev"]
    assert dev["type"] == "duckdb"
    assert dev["schema"] == "main"

    model = loaded["models/example.yml"]
    assert isinstance(model, dict)
    entities = model["entities"]
    customer = _named(entities, "customer")
    orders = _named(entities, "orders")
    assert customer is not None, "customer entity not declared"
    assert orders is not None, "orders entity not declared"

    assert isinstance(orders, dict)
    customer_id = _named(orders["columns"], "customer_id")
    assert customer_id is not None, "orders.customer_id column not declared"
    assert isinstance(customer_id, dict)
    assert "references" in customer_id
    refs = list(_strings(customer_id["references"]))
    assert any(REF_CUSTOMER.search(s) for s in refs), customer_id["references"]