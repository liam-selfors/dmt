# hotdocs-criterion: sha256:776e98cac0d3b38c829801167b4b092704441bacb8c2a3605eff9bd33eac1913
import os

import yaml

import dmt_init


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


EXPECTED = [
    ".gitignore",
    "README.md",
    "dmt_project.yml",
    "models/example.yml",
    "profiles.yml",
]


def _load(path):
    with open(path, "r", encoding="utf-8") as handle:
        return yaml.safe_load(handle.read())


def test_ac_init_002_scaffold_creates_expected_files(tmp_path):
    assert list(tmp_path.iterdir()) == []
    directory = tmp_path / "shop"

    result = dmt_init.scaffold("shop", str(directory))

    returned = [str(p).replace("\\", "/") for p in result]
    assert returned == EXPECTED

    for rel in returned:
        assert os.path.isfile(os.path.join(str(directory), rel)), rel

    loaded = {}
    for rel in returned:
        if rel.endswith(".yml") or rel.endswith(".yaml"):
            loaded[rel] = _load(os.path.join(str(directory), rel))

    project = loaded["dmt_project.yml"]
    assert isinstance(project, dict)
    assert project["name"] == "shop"
    assert project["config-version"] == 1

    profiles = loaded["profiles.yml"]
    assert isinstance(profiles, dict)
    dev = profiles["shop"]["outputs"]["dev"]
    assert dev["type"] == "duckdb"
    assert dev["schema"] == "main"

    example = loaded["models/example.yml"]
    assert isinstance(example, dict)
    entities = {e["name"]: e for e in example["entities"]}
    assert "customer" in entities
    assert "orders" in entities

    orders_columns = {c["name"]: c for c in entities["orders"]["columns"]}
    assert "customer_id" in orders_columns
    assert orders_columns["customer_id"]["references"] == "ref('customer')"