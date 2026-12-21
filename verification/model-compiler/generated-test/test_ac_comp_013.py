# hotdocs-criterion: sha256:1b8014623d4bf6979f10379a56f64e4a48d5142603b45b70b90980f18ce55005
"""AC-COMP-013: foreign key defaults (name, cardinality, optional).

Covers: R-COMP-013
"""
import importlib.util
import json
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


def load_dependency(slug):
    """Load a dependency of the component the way the component reaches it:
    by file path from the gen directory, sharing one copy via sys.modules."""
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file:
            try:
                if os.path.realpath(existing_file) == os.path.realpath(str(path)):
                    return existing
            except OSError:
                pass
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def escape_pointer_segment(segment):
    return str(segment).replace("~", "~0").replace("/", "~1")


def build_positions(data):
    """A positions map with one entry for the root, every mapping value and
    every sequence item, each on its own increasing 1-based line."""
    positions = {}
    counter = [0]

    def walk(value, pointer):
        counter[0] += 1
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for key, child in value.items():
                walk(child, pointer + "/" + escape_pointer_segment(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, pointer + "/" + str(index))

    walk(data, "")
    return positions


MODEL_DATA = {
    "version": 1,
    "entities": [
        {
            "name": "customer",
            "columns": [
                {"name": "customer_id", "type": "bigint", "primary_key": True},
                {"name": "full_name", "type": "string"},
            ],
        },
        {
            "name": "orders",
            "columns": [
                {"name": "order_id", "type": "bigint", "primary_key": True},
                {"name": "billing_id", "type": "bigint", "nullable": False},
                {"name": "shipping_id", "type": "bigint", "nullable": True},
            ],
            "foreign_keys": [
                {"columns": ["billing_id"], "references": "ref('customer')"},
                {"columns": ["shipping_id"], "references": "ref('customer')"},
            ],
        },
        {
            "name": "customer_profile",
            "columns": [
                {
                    "name": "customer_id",
                    "type": "bigint",
                    "primary_key": True,
                    "references": 'ref("customer")',
                },
                {"name": "bio", "type": "string"},
            ],
        },
    ],
}


def make_project(tmp_path):
    project_config = load_dependency("project-config")
    project_dir = tmp_path / "shop"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir.resolve()),
        profile="shop",
        model_paths=["models"],
        fixture_paths=["fixtures"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "main",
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
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return project, target, project_dir.resolve()


def make_documents(project_dir):
    model_file_loader = load_dependency("model-file-loader")
    model_path = project_dir / "models" / "shop.yml"
    # JSON is valid YAML; the file exists so the ref points at something real.
    model_path.write_text(json.dumps(MODEL_DATA, indent=2) + "\n", encoding="utf-8")
    ref = model_file_loader.ModelFileRef(
        package="shop",
        path=str(model_path),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    data = json.loads(json.dumps(MODEL_DATA))
    doc = model_file_loader.RawDocument(
        ref=ref, data=data, positions=build_positions(data)
    )
    return [doc]


def compile_fixture(tmp_path):
    project, target, project_dir = make_project(tmp_path)
    docs = make_documents(project_dir)
    result = model_compiler.compile_documents(docs, project, target)
    diagnostics = list(field(result, "diagnostics"))
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], "unexpected compile errors: " + repr(
        [str(d) for d in errors]
    )
    manifest = field(result, "manifest")
    assert manifest is not None
    return manifest


def node_of(manifest, unique_id):
    nodes = field(manifest, "nodes")
    assert unique_id in nodes, "missing node " + repr(unique_id) + " in " + repr(
        sorted(nodes)
    )
    return nodes[unique_id]


def test_orders_foreign_key_names_optional_and_cardinality(tmp_path):
    manifest = compile_fixture(tmp_path)
    orders = node_of(manifest, "entity.shop.orders")
    fks = list(field(orders, "foreign_keys"))

    assert len(fks) == 2
    assert [field(fk, "name") for fk in fks] == [
        "fk_orders_customer",
        "fk_orders_customer_2",
    ]
    assert [list(field(fk, "columns")) for fk in fks] == [
        ["billing_id"],
        ["shipping_id"],
    ]
    optional = [field(fk, "optional") for fk in fks]
    assert optional[0] is False
    assert optional[1] is True
    assert [field(fk, "cardinality") for fk in fks] == [
        "many_to_one",
        "many_to_one",
    ]
    for fk in fks:
        assert field(fk, "ref_unique_id") == "entity.shop.customer"


def test_customer_profile_foreign_key_is_one_to_one(tmp_path):
    manifest = compile_fixture(tmp_path)
    profile = node_of(manifest, "entity.shop.customer_profile")
    fks = list(field(profile, "foreign_keys"))

    assert len(fks) == 1
    fk = fks[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "entity.shop.customer"
    assert field(fk, "cardinality") == "one_to_one"