# hotdocs-criterion: sha256:8372cec400511f752e43fcf9948d334a5be62db88cd1eee6e3883df6a1ae3144
"""AC-INIT-002: scaffold creates the documented project files.

Given an empty temp directory
When scaffold("shop", <tmp>/shop) is called and every created YAML file is
loaded with yaml.safe_load
Then it returns [".gitignore", "README.md", "dmt_project.yml",
"models/example.yml", "profiles.yml"], dmt_project.yml has name shop and
config-version 1, profiles.yml has shop.outputs.dev.type duckdb with schema
main, and models/example.yml declares customer and orders with
orders.customer_id referencing ref('customer').
"""

import pytest

import dmt_init


EXPECTED_FILES = [
    ".gitignore",
    "README.md",
    "dmt_project.yml",
    "models/example.yml",
    "profiles.yml",
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _normalize(path):
    return str(path).replace("\\", "/")


def test_ac_init_002_scaffold_creates_documented_files(tmp_path):
    yaml = pytest.importorskip("yaml")

    workdir = tmp_path / "work"
    workdir.mkdir()
    assert list(workdir.iterdir()) == []

    target = workdir / "shop"
    result = dmt_init.scaffold("shop", str(target))

    # Return value: the created file paths, relative and sorted.
    assert result is not None
    returned = [_normalize(p) for p in result]
    assert returned == EXPECTED_FILES

    # Every returned file exists under the directory.
    assert target.is_dir()
    for rel in EXPECTED_FILES:
        assert (target / rel).is_file(), rel

    # Load every created YAML file with yaml.safe_load.
    loaded = {}
    for rel in EXPECTED_FILES:
        if rel.endswith(".yml") or rel.endswith(".yaml"):
            with open(str(target / rel), "r", encoding="utf-8") as handle:
                loaded[rel] = yaml.safe_load(handle)

    assert set(loaded) == {"dmt_project.yml", "models/example.yml", "profiles.yml"}

    # dmt_project.yml
    project = loaded["dmt_project.yml"]
    assert isinstance(project, dict)
    assert project.get("name") == "shop"
    assert project.get("config-version") == 1

    # profiles.yml
    profiles = loaded["profiles.yml"]
    assert isinstance(profiles, dict)
    assert "shop" in profiles
    shop_profile = profiles["shop"]
    assert isinstance(shop_profile, dict)
    outputs = shop_profile.get("outputs")
    assert isinstance(outputs, dict)
    dev = outputs.get("dev")
    assert isinstance(dev, dict)
    assert dev.get("type") == "duckdb"
    assert dev.get("schema") == "main"

    # models/example.yml
    example = loaded["models/example.yml"]
    assert isinstance(example, dict)
    entities = example.get("entities")
    assert isinstance(entities, list)
    by_name = {}
    for entity in entities:
        assert isinstance(entity, dict)
        by_name[entity.get("name")] = entity
    assert "customer" in by_name
    assert "orders" in by_name

    orders_columns = by_name["orders"].get("columns")
    assert isinstance(orders_columns, list)
    customer_id = [c for c in orders_columns if isinstance(c, dict) and c.get("name") == "customer_id"]
    assert len(customer_id) == 1
    assert customer_id[0].get("references") == "ref('customer')"