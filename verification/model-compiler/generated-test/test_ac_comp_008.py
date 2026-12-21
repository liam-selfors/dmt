# hotdocs-criterion: sha256:32cb9870cadc3999a2182503e339db572e51b27c1eb1d7113354caa62e718b1e
import dataclasses
import importlib.util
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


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


def _project(project_config, project_dir):
    return project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir),
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "public",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "public",
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _target(project_config):
    return project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="shop",
        threads=4,
        credentials={"host": "localhost", "user": "dmt", "port": 5432, "dbname": "shop", "database": "shop"},
    )


YAML_TEXT = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: code\n"
    "        type: string\n"
    "        unique: true\n"
    "      - name: a\n"
    "        type: integer\n"
    "      - name: b\n"
    "        type: integer\n"
    "      - name: c\n"
    "        type: integer\n"
    "    unique_keys:\n"
    "      - columns: [a, b]\n"
    "    indexes:\n"
    "      - columns: [c]\n"
    "    checks:\n"
    "      - expression: \"a > 0\"\n"
    "      - name: ck_named\n"
    "        expression: \"b > 0\"\n"
    "      - expression: \"c > 0\"\n"
)

DATA = {
    "version": 1,
    "entities": [
        {
            "name": "orders",
            "columns": [
                {"name": "code", "type": "string", "unique": True},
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

POSITIONS = {
    "": 1,
    "/version": 1,
    "/entities": 3,
    "/entities/0": 3,
    "/entities/0/name": 3,
    "/entities/0/columns": 5,
    "/entities/0/columns/0": 5,
    "/entities/0/columns/0/name": 5,
    "/entities/0/columns/0/type": 6,
    "/entities/0/columns/0/unique": 7,
    "/entities/0/columns/1": 8,
    "/entities/0/columns/1/name": 8,
    "/entities/0/columns/1/type": 9,
    "/entities/0/columns/2": 10,
    "/entities/0/columns/2/name": 10,
    "/entities/0/columns/2/type": 11,
    "/entities/0/columns/3": 12,
    "/entities/0/columns/3/name": 12,
    "/entities/0/columns/3/type": 13,
    "/entities/0/unique_keys": 15,
    "/entities/0/unique_keys/0": 15,
    "/entities/0/unique_keys/0/columns": 15,
    "/entities/0/unique_keys/0/columns/0": 15,
    "/entities/0/unique_keys/0/columns/1": 15,
    "/entities/0/indexes": 17,
    "/entities/0/indexes/0": 17,
    "/entities/0/indexes/0/columns": 17,
    "/entities/0/indexes/0/columns/0": 17,
    "/entities/0/checks": 19,
    "/entities/0/checks/0": 19,
    "/entities/0/checks/0/expression": 19,
    "/entities/0/checks/1": 20,
    "/entities/0/checks/1/name": 20,
    "/entities/0/checks/1/expression": 21,
    "/entities/0/checks/2": 22,
    "/entities/0/checks/2/expression": 22,
}


def test_ac_comp_008_default_constraint_and_index_names(tmp_path):
    project_config = _load_dep("project-config")
    loader = _load_dep("model-file-loader")

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    model_path = models_dir / "orders.yml"
    model_path.write_text(YAML_TEXT)

    ref = loader.ModelFileRef(
        package="shop",
        path=str(model_path),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    doc = loader.RawDocument(ref=ref, data=DATA, positions=dict(POSITIONS))

    project = _project(project_config, project_dir)
    target = _target(project_config)

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = field(result, "diagnostics")
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert result.ok is True

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]

    unique_names = [field(k, "name") for k in field(node, "unique_keys")]
    assert unique_names == ["uq_orders_a_b", "uq_orders_code"]
    unique_cols = [list(field(k, "columns")) for k in field(node, "unique_keys")]
    assert unique_cols == [["a", "b"], ["code"]]

    index_names = [field(i, "name") for i in field(node, "indexes")]
    assert index_names == ["ix_orders_c"]

    checks = field(node, "checks")
    assert [field(c, "name") for c in checks] == ["ck_orders_1", "ck_named", "ck_orders_2"]
    assert [field(c, "expression") for c in checks] == ["a > 0", "b > 0", "c > 0"]