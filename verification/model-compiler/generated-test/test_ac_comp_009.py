# hotdocs-criterion: sha256:63a4e28d34b454555f1d14256062a92c97068a4793f4e45e354ddd20371d6ec3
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _escape(seg):
    return str(seg).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [1]

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _project(tmp_path):
    pc = _dep("project-config")
    return pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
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
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _target():
    pc = _dep("project-config")
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _doc(tmp_path, entities):
    mfl = _dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(models / "shop.yml"),
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": entities}
    return mfl.RawDocument(ref=ref, data=data, positions=_positions(data))


def _customer():
    return {
        "name": "customer",
        "columns": [{"name": "id", "type": "bigint"}, {"name": "label", "type": "string"}],
        "primary_key": ["id"],
    }


def _orders():
    return {
        "name": "orders",
        "columns": [
            {"name": "order_id", "type": "bigint"},
            {"name": "customer_id", "type": "bigint", "references": "ref('customer')"},
        ],
        "primary_key": ["order_id"],
    }


def _pair():
    return {
        "name": "pair",
        "columns": [{"name": "a", "type": "integer"}, {"name": "b", "type": "integer"}],
        "primary_key": ["a", "b"],
    }


def _line_item():
    return {
        "name": "line_item",
        "columns": [
            {"name": "line_id", "type": "bigint"},
            {"name": "x", "type": "integer", "references": "ref('pair')"},
        ],
        "primary_key": ["line_id"],
    }


def test_column_references_adds_single_column_fk(tmp_path):
    doc = _doc(tmp_path, [_customer(), _orders()])
    result = model_compiler.compile_documents([doc], _project(tmp_path), _target())
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    matching = [fk for fk in fks if field(fk, "name") == "fk_orders_customer"]
    assert len(matching) == 1, [field(fk, "name") for fk in fks]
    fk = matching[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "entity.shop.customer"
    assert list(field(fk, "referenced_columns")) == ["id"]


def test_column_references_to_composite_pk_gives_e219(tmp_path):
    doc = _doc(tmp_path, [_customer(), _orders(), _pair(), _line_item()])
    result = model_compiler.compile_documents([doc], _project(tmp_path), _target())
    diags = field(result, "diagnostics")
    e219 = [d for d in diags if field(d, "code") == "E219"]
    assert e219, [str(d) for d in diags]
    assert all(field(d, "severity") == "error" for d in e219)
    for d in e219:
        node = field(d, "node")
        if node is not None:
            assert node == "entity.shop.line_item"
    assert field(result, "manifest") is None
    assert not result.ok