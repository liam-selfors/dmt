# hotdocs-criterion: sha256:f2983adc93ceb1fd67489c675ca1864b45f94249244aa036de420c4677a7a878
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _project_config():
    path, module_name = _dep_path("project-config")
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


PROFILES = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)


def _entity_file(name, schema):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: " + name + "\n"
        "    schema: " + schema + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
    )


def _compile(tmp_dir, a_name, a_schema, b_name, b_schema):
    proj = Path(tmp_dir)
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "profiles.yml").write_text(PROFILES)
    models = proj / "models"
    models.mkdir(exist_ok=True)
    (models / "a.yml").write_text(_entity_file(a_name, a_schema))
    (models / "b.yml").write_text(_entity_file(b_name, b_schema))
    pc = _project_config()
    project = pc.load_project(str(proj))
    target = pc.load_target(project, profiles_dir=str(proj))
    return model_compiler.compile_project(project, target)


def _assert_e201_at_b(result):
    assert field(result, "ok") is False
    assert field(result, "manifest") is None
    diags = field(result, "diagnostics")
    matches = [
        d for d in diags
        if field(d, "code") == "E201" and field(d, "path") == "models/b.yml"
    ]
    assert matches, [str(d) for d in diags]
    assert all(field(d, "severity") == "error" for d in matches)


def test_same_name_differing_case_same_schema_is_e201(tmp_path):
    result = _compile(tmp_path / "p1", "Customer", "core", "customer", "core")
    _assert_e201_at_b(result)


def test_same_unique_id_different_schema_is_e201(tmp_path):
    result = _compile(tmp_path / "p2", "client", "core", "Client", "sales")
    _assert_e201_at_b(result)


def test_distinct_names_compile_ok(tmp_path):
    result = _compile(tmp_path / "p3", "client", "core", "account", "sales")
    diags = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert "entity.shop.client" in nodes
    assert "entity.shop.account" in nodes
    assert not any(field(d, "code") == "E201" for d in diags)