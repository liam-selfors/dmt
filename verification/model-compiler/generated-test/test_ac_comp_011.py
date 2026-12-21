# hotdocs-criterion: sha256:36ae64a29f4431737e80ab50843be280a2d3f19a9eddd8e5b7ef34437ac151f6
"""AC-COMP-011: foreign key referenced_columns defaulting and validation (E208/E209)."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


CUSTOMER_YAML = (
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
    "    primary_key: [id]\n"
    "    unique_keys:\n"
    "      - columns: [email]\n"
)

ORDERS_HEAD = (
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "      - name: customer_email\n"
    "        type: string\n"
    "      - name: customer_name\n"
    "        type: string\n"
    "      - name: a\n"
    "        type: bigint\n"
    "      - name: b\n"
    "        type: bigint\n"
    "    primary_key: [id]\n"
    "    foreign_keys:\n"
)

FK_UNSET = (
    "      - columns: [customer_id]\n"
    "        references: ref('customer')\n"
)
FK_EMAIL = (
    "      - columns: [customer_email]\n"
    "        references: ref('customer')\n"
    "        referenced_columns: [email]\n"
)
FK_NAME = (
    "      - columns: [customer_name]\n"
    "        references: ref('customer')\n"
    "        referenced_columns: [name]\n"
)
FK_COUNT = (
    "      - columns: [a, b]\n"
    "        references: ref('customer')\n"
    "        referenced_columns: [id]\n"
)


def _compile(tmp_path, fk_text):
    project_config = _dependency("project-config")
    model_file_loader = _dependency("model-file-loader")

    proj_dir = tmp_path / "proj"
    (proj_dir / "models").mkdir(parents=True)
    (proj_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    model = "version: 1\nentities:\n" + CUSTOMER_YAML + ORDERS_HEAD + fk_text
    (proj_dir / "models" / "model.yml").write_text(model)

    project = project_config.load_project(str(proj_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    docs = model_file_loader.load_all(project, target=target)
    return model_compiler.compile_documents(docs, project, target)


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def _lower(cols):
    return [str(c).lower() for c in cols]


def test_unset_defaults_to_pk_and_unique_key_accepted(tmp_path):
    result = _compile(tmp_path, FK_UNSET + FK_EMAIL)
    codes = _codes(result)
    assert "E208" not in codes, codes
    assert "E209" not in codes, codes
    assert field(result, "ok") is True, [str(d) for d in field(result, "diagnostics")]

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    by_cols = {tuple(_lower(field(fk, "columns"))): fk for fk in fks}

    first = by_cols[("customer_id",)]
    assert field(first, "ref_unique_id") == "entity.shop.customer"
    assert _lower(field(first, "referenced_columns")) == ["id"]

    second = by_cols[("customer_email",)]
    assert field(second, "ref_unique_id") == "entity.shop.customer"
    assert _lower(field(second, "referenced_columns")) == ["email"]


def test_non_key_referenced_columns_gives_e208(tmp_path):
    result = _compile(tmp_path, FK_NAME)
    codes = _codes(result)
    assert "E208" in codes, codes
    assert "E209" not in codes, codes
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    e208 = [d for d in field(result, "diagnostics") if field(d, "code") == "E208"]
    assert all(field(d, "severity") == "error" for d in e208)


def test_count_mismatch_gives_e209(tmp_path):
    result = _compile(tmp_path, FK_COUNT)
    codes = _codes(result)
    assert "E209" in codes, codes
    assert "E208" not in codes, codes
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    e209 = [d for d in field(result, "diagnostics") if field(d, "code") == "E209"]
    assert all(field(d, "severity") == "error" for d in e209)


def test_all_four_together(tmp_path):
    result = _compile(tmp_path, FK_UNSET + FK_EMAIL + FK_NAME + FK_COUNT)
    codes = _codes(result)
    assert "E208" in codes, codes
    assert "E209" in codes, codes
    assert field(result, "ok") is False
    assert field(result, "manifest") is None