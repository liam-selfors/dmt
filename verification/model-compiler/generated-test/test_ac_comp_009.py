# hotdocs-criterion: sha256:36109866f73bec6ba6511fb1027bdc497ed02dade0f41c407b9929b8f9948eb5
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


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f is not None and Path(f).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _positions(data):
    positions = {}
    counter = [1]

    def esc(seg):
        return str(seg).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _project(tmp_path):
    project_config = _dep("project-config")
    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path.resolve()),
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
    return project, target


def _doc(tmp_path, entities):
    loader = _dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(exist_ok=True)
    abs_path = str((models / "shop.yml").resolve())
    ref = loader.ModelFileRef(
        package="shop",
        path=abs_path,
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": entities}
    return loader.RawDocument(ref=ref, data=data, positions=_positions(data))


def _customer():
    return {
        "name": "customer",
        "columns": [{"name": "id", "type": "bigint"}],
        "primary_key": ["id"],
    }


def _orders():
    return {
        "name": "orders",
        "columns": [
            {"name": "id", "type": "bigint"},
            {"name": "customer_id", "type": "bigint", "references": "ref('customer')"},
        ],
        "primary_key": ["id"],
    }


def _pair():
    return {
        "name": "pair",
        "columns": [
            {"name": "a", "type": "integer"},
            {"name": "b", "type": "integer"},
        ],
        "primary_key": ["a", "b"],
    }


def _line_item():
    return {
        "name": "line_item",
        "columns": [
            {"name": "id", "type": "bigint"},
            {"name": "x", "type": "integer", "references": "ref('pair')"},
        ],
        "primary_key": ["id"],
    }


def test_column_references_adds_single_column_foreign_key(tmp_path):
    project, target = _project(tmp_path)
    doc = _doc(tmp_path, [_customer(), _orders()])

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = field(result, "diagnostics")
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    assert "entity.shop.orders" in nodes
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    matching = [fk for fk in fks if field(fk, "name") == "fk_orders_customer"]
    assert len(matching) == 1, [field(fk, "name") for fk in fks]
    fk = matching[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "entity.shop.customer"
    assert list(field(fk, "referenced_columns")) == ["id"]


def test_column_references_to_composite_primary_key_is_e219(tmp_path):
    project, target = _project(tmp_path)
    doc = _doc(tmp_path, [_customer(), _orders(), _pair(), _line_item()])

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = field(result, "diagnostics")
    e219 = [d for d in diagnostics if field(d, "code") == "E219"]
    assert e219, [str(d) for d in diagnostics]
    assert all(field(d, "severity") == "error" for d in e219)
    assert any(field(d, "node") == "entity.shop.line_item" for d in e219), [
        str(d) for d in e219
    ]
    assert not any(field(d, "node") == "entity.shop.orders" for d in e219)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None