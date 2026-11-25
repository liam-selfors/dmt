# hotdocs-criterion: sha256:807bc570e045b2d11a0cdfb446df57c969758ba4378868473e988762bf970cd0
import importlib.util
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


def _load_dependency(slug):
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


def _build_inputs(tmp_path):
    project_config = _load_dependency("project-config")
    loader = _load_dependency("model-file-loader")

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")

    yaml_text = (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: a\n"
        "        type: integer\n"
        "      - name: b\n"
        "        type: integer\n"
        "      - name: c\n"
        "        type: integer\n"
        "      - name: code\n"
        "        type: string\n"
        "        unique: true\n"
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
    file_path = models_dir / "orders.yml"
    file_path.write_text(yaml_text)

    data = {
        "version": 1,
        "entities": [
            {
                "name": "orders",
                "columns": [
                    {"name": "a", "type": "integer"},
                    {"name": "b", "type": "integer"},
                    {"name": "c", "type": "integer"},
                    {"name": "code", "type": "string", "unique": True},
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
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
        "/entities/0/columns/0": 5,
        "/entities/0/columns/0/name": 5,
        "/entities/0/columns/0/type": 6,
        "/entities/0/columns/1": 7,
        "/entities/0/columns/1/name": 7,
        "/entities/0/columns/1/type": 8,
        "/entities/0/columns/2": 9,
        "/entities/0/columns/2/name": 9,
        "/entities/0/columns/2/type": 10,
        "/entities/0/columns/3": 11,
        "/entities/0/columns/3/name": 11,
        "/entities/0/columns/3/type": 12,
        "/entities/0/columns/3/unique": 13,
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

    ref = loader.ModelFileRef(
        package="shop",
        path=str(file_path.resolve()),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    doc = loader.RawDocument(ref=ref, data=data, positions=positions)

    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir.resolve()),
        profile="shop",
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "public",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "public",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="shop",
        threads=4,
        credentials={
            "host": "localhost",
            "port": 5432,
            "user": "dmt",
            "dbname": "shop",
        },
    )
    return [doc], project, target


def test_ac_comp_008_default_constraint_names(tmp_path):
    docs, project, target = _build_inputs(tmp_path)

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = field(result, "diagnostics")
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")

    node = None
    if "entity.shop.orders" in nodes:
        node = nodes["entity.shop.orders"]
    else:
        for value in nodes.values():
            if field(value, "name") == "orders":
                node = value
                break
    assert node is not None, list(nodes)

    unique_names = [field(uk, "name") for uk in field(node, "unique_keys")]
    assert unique_names == ["uq_orders_a_b", "uq_orders_code"]

    unique_columns = [list(field(uk, "columns")) for uk in field(node, "unique_keys")]
    assert unique_columns == [["a", "b"], ["code"]]

    index_names = [field(ix, "name") for ix in field(node, "indexes")]
    assert index_names == ["ix_orders_c"]

    check_names = [field(ck, "name") for ck in field(node, "checks")]
    assert check_names == ["ck_orders_1", "ck_named", "ck_orders_2"]