# hotdocs-criterion: sha256:bef545d702a9a3b1cde795c8319ee77b871f20e5426d7e00413ae7a421425090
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


MODEL_YAML = (
    "version: 1\n"
    "sources:\n"
    "  - name: ext\n"
    "    schema: ext_schema\n"
    "    tables:\n"
    "      - name: regions\n"
    "        columns: []\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: cust_int\n"
    "        type: integer\n"
    "      - name: cust_str\n"
    "        type: string\n"
    "      - name: cust_dec\n"
    "        type: decimal(10,2)\n"
    "      - name: region_id\n"
    "        type: integer\n"
    "    foreign_keys:\n"
    "      - columns: [cust_int]\n"
    "        references: ref('customer')\n"
    "      - columns: [cust_str]\n"
    "        references: ref('customer')\n"
    "      - columns: [cust_dec]\n"
    "        references: ref('customer')\n"
    "      - columns: [region_id]\n"
    "        references: source('ext', 'regions')\n"
    "        referenced_columns: [region_id]\n"
)


def _setup(tmp_path):
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n"
    )
    (project_dir / "models" / "model.yml").write_text(MODEL_YAML)
    return project_dir


def test_ac_comp_012_fk_type_compatibility(tmp_path):
    project_config = _load_dep("project-config")
    model_file_loader = _load_dep("model-file-loader")

    project_dir = _setup(tmp_path)
    project = project_config.load_project(str(project_dir))
    target = project_config.load_target(project, profiles_dir=str(project_dir))
    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 1

    result = model_compiler.compile_documents(docs, project, target)
    diagnostics = list(field(result, "diagnostics"))

    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    e210 = [d for d in errors if field(d, "code") == "E210"]

    # Only the string and decimal foreign keys fail, each with E210.
    assert len(e210) == 2, [str(d) for d in diagnostics]
    non_e210_errors = [d for d in errors if field(d, "code") != "E210"]
    assert non_e210_errors == [], [str(d) for d in non_e210_errors]

    messages = [field(d, "message") for d in e210]

    str_msgs = [m for m in messages if "cust_str" in m]
    dec_msgs = [m for m in messages if "cust_dec" in m]
    assert len(str_msgs) == 1, messages
    assert len(dec_msgs) == 1, messages

    # Each names both types (child and parent) and the parent column.
    assert "string" in str_msgs[0], str_msgs[0]
    assert "bigint" in str_msgs[0], str_msgs[0]
    assert "decimal" in dec_msgs[0], dec_msgs[0]
    assert "bigint" in dec_msgs[0], dec_msgs[0]

    # The integer one and the source one are accepted.
    for m in messages:
        assert "cust_int" not in m, m
        assert "region_id" not in m, m

    assert field(result, "ok") is False
    assert field(result, "manifest") is None