# hotdocs-criterion: sha256:a8091679895c24c9c0810b4ba1f9d7cb40f300635f98669289aeb6759c3cbc9a
import importlib.util
import sys
from pathlib import Path

import pytest

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


CUSTOMER = (
    "version: 1\n"
    "entities:\n"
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


def _orders(fk_columns, referenced):
    text = (
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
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
        "    primary_key: [order_id]\n"
        "    foreign_keys:\n"
        "      - columns: [" + ", ".join(fk_columns) + "]\n"
        "        references: ref('customer')\n"
    )
    if referenced is not None:
        text += "        referenced_columns: [" + ", ".join(referenced) + "]\n"
    return text


def _compile(tmp_path, fk_columns, referenced):
    project_config = _load_dep("project-config")
    model_file_loader = _load_dep("model-file-loader")

    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "models" / "shop.yml").write_text(
        CUSTOMER + _orders(fk_columns, referenced)
    )

    project = project_config.load_project(str(proj))
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "main"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "main"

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


def _orders_fk(result):
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    fks = field(node, "foreign_keys")
    assert len(fks) == 1
    return fks[0]


def test_unset_referenced_columns_resolves_to_primary_key(tmp_path):
    result = _compile(tmp_path, ["customer_id"], None)
    assert field(result, "ok"), [str(d) for d in field(result, "diagnostics")]
    fk = _orders_fk(result)
    assert [c.lower() for c in field(fk, "referenced_columns")] == ["id"]
    assert field(fk, "ref_unique_id") == "entity.shop.customer"


def test_referenced_columns_matching_unique_key_is_accepted(tmp_path):
    result = _compile(tmp_path, ["customer_email"], ["email"])
    codes = _codes(result)
    assert field(result, "ok"), [str(d) for d in field(result, "diagnostics")]
    assert "E208" not in codes
    assert "E209" not in codes
    fk = _orders_fk(result)
    assert [c.lower() for c in field(fk, "referenced_columns")] == ["email"]


def test_referenced_columns_not_a_key_gives_e208(tmp_path):
    result = _compile(tmp_path, ["customer_name"], ["name"])
    codes = _codes(result)
    assert not field(result, "ok")
    assert field(result, "manifest") is None
    assert "E208" in codes, codes


def test_column_count_mismatch_gives_e209(tmp_path):
    result = _compile(tmp_path, ["a", "b"], ["id"])
    codes = _codes(result)
    assert not field(result, "ok")
    assert field(result, "manifest") is None
    assert "E209" in codes, codes