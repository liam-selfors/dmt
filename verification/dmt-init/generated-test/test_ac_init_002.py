# hotdocs-criterion: sha256:da208d7df6d1f524a942d1641eca245fc6aaa2d208972a4c126e2d808a6857a2
import importlib
import os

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


def _yaml_module():
    try:
        return importlib.import_module("yaml")
    except ImportError:
        return None


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def test_ac_init_002_scaffold_creates_expected_files(tmp_path):
    directory = tmp_path / "shop"
    result = dmt_init.scaffold("shop", str(directory))

    returned = [str(p).replace("\\", "/") for p in result]
    assert returned == EXPECTED_FILES

    for rel in EXPECTED_FILES:
        assert (directory / rel).is_file(), rel

    yaml = _yaml_module()

    project_text = _read(directory / "dmt_project.yml")
    profiles_text = _read(directory / "profiles.yml")
    example_text = _read(directory / "models" / "example.yml")

    if yaml is not None:
        project = yaml.safe_load(project_text)
        assert isinstance(project, dict)
        assert project["name"] == "shop"
        assert project["config-version"] == 1

        profiles = yaml.safe_load(profiles_text)
        assert isinstance(profiles, dict)
        dev = profiles["shop"]["outputs"]["dev"]
        assert dev["type"] == "duckdb"
        assert dev["schema"] == "main"

        example = yaml.safe_load(example_text)
        assert isinstance(example, dict)
        entities = example["entities"]
        by_name = {e["name"]: e for e in entities}
        assert "customer" in by_name
        assert "orders" in by_name
        orders_cols = {c["name"]: c for c in by_name["orders"]["columns"]}
        assert "customer_id" in orders_cols
        assert orders_cols["customer_id"]["references"] == "ref('customer')"
    else:
        project_lines = [ln.strip() for ln in project_text.splitlines()]
        assert any(
            ln in ("name: shop", "name: 'shop'", 'name: "shop"')
            for ln in project_lines
        )
        assert "config-version: 1" in project_lines

        profiles_lines = [ln.strip() for ln in profiles_text.splitlines()]
        assert any(ln.startswith("shop:") for ln in profiles_lines)
        assert "outputs:" in profiles_lines
        assert any(ln.startswith("dev:") for ln in profiles_lines)
        assert "type: duckdb" in profiles_lines
        assert "schema: main" in profiles_lines

        assert "- name: customer" in example_text
        assert "- name: orders" in example_text
        assert "- name: customer_id" in example_text
        assert "references: \"ref('customer')\"" in example_text
        # the reference belongs to the orders entity's customer_id column
        orders_pos = example_text.index("- name: orders")
        cid_pos = example_text.index("- name: customer_id")
        ref_pos = example_text.index("references: \"ref('customer')\"")
        assert orders_pos < cid_pos < ref_pos