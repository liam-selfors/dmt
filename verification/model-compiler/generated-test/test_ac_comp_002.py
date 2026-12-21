# hotdocs-criterion: sha256:aaac53726c049e4d320775f276338063deaa18ef4da417e7a51cef00aeb7572e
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
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _project_config():
    base = _gen_dir() / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "project_config")


def _entity_yaml(name, schema):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: " + name + "\n"
        "    schema: " + schema + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
    )


def _make_project(root, a_name, a_schema, b_name, b_schema):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    models = root / "models"
    models.mkdir()
    (models / "a.yml").write_text(_entity_yaml(a_name, a_schema))
    (models / "b.yml").write_text(_entity_yaml(b_name, b_schema))
    return root


def _compile(root):
    pc = _project_config()
    project = pc.load_project(str(root.resolve()))
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": str(root / "dev.duckdb")},
    )
    return model_compiler.compile_project(project, target)


def _has_e201_at_b(result):
    for d in field(result, "diagnostics"):
        if (
            field(d, "code") == "E201"
            and field(d, "path") == "models/b.yml"
            and field(d, "severity") == "error"
        ):
            return True
    return False


def _describe(result):
    return [str(d) for d in field(result, "diagnostics")]


def test_case_differing_names_same_schema_is_e201(tmp_path):
    root = _make_project(tmp_path / "p1", "Customer", "core", "customer", "core")
    result = _compile(root)
    assert field(result, "ok") is False, _describe(result)
    assert _has_e201_at_b(result), _describe(result)
    assert field(result, "manifest") is None


def test_same_name_different_schema_is_still_e201(tmp_path):
    root = _make_project(tmp_path / "p2", "client", "core", "Client", "sales")
    result = _compile(root)
    assert field(result, "ok") is False, _describe(result)
    assert _has_e201_at_b(result), _describe(result)
    assert field(result, "manifest") is None


def test_distinct_names_compile_ok(tmp_path):
    root = _make_project(tmp_path / "p3", "client", "core", "account", "sales")
    result = _compile(root)
    assert field(result, "ok") is True, _describe(result)
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.client" in nodes
    assert "entity.shop.account" in nodes
    assert not any(
        field(d, "code") == "E201" for d in field(result, "diagnostics")
    )