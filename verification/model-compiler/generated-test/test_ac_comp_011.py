# hotdocs-criterion: sha256:e730b07eb31d6aedb7049fc6273856d13ae75b46f0234a2b08535adc3a0820d8
"""AC-COMP-011: referenced_columns defaulting and validation (R-COMP-011).

Given customer with primary key [id] and unique key [email], and foreign keys
to it with referenced_columns unset, [email], [name], and columns [a, b] with
referenced_columns [id]
When compile_documents runs
Then the first resolves to [id], the second is accepted, the third gives E208,
the fourth gives E209
"""

import importlib.util
import os
import sys
from pathlib import Path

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


def _dep(slug):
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


def _model_yaml(fk_lines):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "      - name: email\n"
        "        type: string\n"
        "      - name: name\n"
        "        type: string\n"
        "    primary_key: [id]\n"
        "    unique_keys:\n"
        "      - columns: [email]\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "      - name: cust_id\n"
        "        type: integer\n"
        "      - name: cust_email\n"
        "        type: string\n"
        "      - name: cust_name\n"
        "        type: string\n"
        "      - name: a\n"
        "        type: integer\n"
        "      - name: b\n"
        "        type: integer\n"
        "    primary_key: [id]\n"
        "    foreign_keys:\n" + fk_lines
    )


def _compile(tmp_path, fk_lines):
    project_config = _dep("project-config")
    model_file_loader = _dep("model-file-loader")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models" / "shop.yml").write_text(
        _model_yaml(fk_lines), encoding="utf-8"
    )

    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": os.path.join(str(tmp_path), "dev.duckdb")},
    )
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "main"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "main"

    docs = model_file_loader.load_all(project, target=target)
    return model_compiler.compile_documents(docs, project, target)


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def _errors(result):
    return [
        field(d, "code")
        for d in field(result, "diagnostics")
        if field(d, "severity") == "error"
    ]


def test_unset_referenced_columns_defaults_to_primary_key(tmp_path):
    fk = (
        "      - columns: [cust_id]\n"
        "        references: ref('customer')\n"
    )
    result = _compile(tmp_path, fk)
    assert _errors(result) == [], [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    fk_obj = fks[0]
    assert field(fk_obj, "ref_unique_id") == "entity.shop.customer"
    assert [c.lower() for c in field(fk_obj, "referenced_columns")] == ["id"]


def test_referenced_columns_matching_unique_key_is_accepted(tmp_path):
    fk = (
        "      - columns: [cust_email]\n"
        "        references: ref('customer')\n"
        "        referenced_columns: [email]\n"
    )
    result = _compile(tmp_path, fk)
    assert "E208" not in _codes(result)
    assert "E209" not in _codes(result)
    assert _errors(result) == [], [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None
    orders = field(manifest, "nodes")["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    assert len(fks) == 1
    assert [c.lower() for c in field(fks[0], "referenced_columns")] == ["email"]


def test_referenced_columns_not_a_key_gives_e208(tmp_path):
    fk = (
        "      - columns: [cust_name]\n"
        "        references: ref('customer')\n"
        "        referenced_columns: [name]\n"
    )
    result = _compile(tmp_path, fk)
    assert "E208" in _errors(result), [
        str(d) for d in field(result, "diagnostics")
    ]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_column_count_mismatch_gives_e209(tmp_path):
    fk = (
        "      - columns: [a, b]\n"
        "        references: ref('customer')\n"
        "        referenced_columns: [id]\n"
    )
    result = _compile(tmp_path, fk)
    assert "E209" in _errors(result), [
        str(d) for d in field(result, "diagnostics")
    ]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None