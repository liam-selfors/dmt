# hotdocs-criterion: sha256:05298ed3edf03e9b5675fed4131060dfbd30fb5e6e90e3b7cb943844c82de130
import importlib.util
import os
import sys
from pathlib import Path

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
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def test_ac_comp_008_default_constraint_names(tmp_path):
    project_config = _load_dep("project-config")
    model_file_loader = _load_dep("model-file-loader")

    proj_dir = tmp_path / "proj"
    (proj_dir / "models").mkdir(parents=True)
    (proj_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )

    project = project_config.load_project(str(proj_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="shopdb",
        threads=4,
        credentials={"host": "localhost", "dbname": "shopdb", "user": "u"},
    )
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "public"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "public"

    data = {
        "version": 1,
        "entities": [
            {
                "name": "orders",
                "columns": [
                    {"name": "code", "type": "string(20)", "unique": True},
                    {"name": "a", "type": "integer"},
                    {"name": "b", "type": "integer"},
                    {"name": "c", "type": "integer"},
                ],
                "unique_keys": [{"columns": ["a", "b"]}],
                "indexes": [{"columns": ["c"]}],
                "checks": [
                    {"expression": "a > 0"},
                    {"name": "ck_named", "expression": "b > 0"},
                    {"expression": "c > 0"},
                ],
            }
        ],
    }

    yaml_text = (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - {name: code, type: string(20), unique: true}\n"
        "      - {name: a, type: integer}\n"
        "      - {name: b, type: integer}\n"
        "      - {name: c, type: integer}\n"
        "    unique_keys:\n"
        "      - {columns: [a, b]}\n"
        "    indexes:\n"
        "      - {columns: [c]}\n"
        "    checks:\n"
        "      - {expression: \"a > 0\"}\n"
        "      - {name: ck_named, expression: \"b > 0\"}\n"
        "      - {expression: \"c > 0\"}\n"
    )
    model_path = proj_dir / "models" / "orders.yml"
    model_path.write_text(yaml_text, encoding="utf-8")

    ref = model_file_loader.ModelFileRef(
        package="shop",
        path=str(model_path),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
    }
    doc = model_file_loader.RawDocument(
        ref=ref, data=data, positions=positions, scalar_texts={}
    )

    result = model_compiler.compile_documents([doc], project, target)

    diags = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]

    uq_names = [field(k, "name") for k in field(node, "unique_keys")]
    assert uq_names == ["uq_orders_a_b", "uq_orders_code"]

    ix_names = [field(i, "name") for i in field(node, "indexes")]
    assert ix_names == ["ix_orders_c"]

    ck_names = [field(c, "name") for c in field(node, "checks")]
    assert ck_names == ["ck_orders_1", "ck_named", "ck_orders_2"]