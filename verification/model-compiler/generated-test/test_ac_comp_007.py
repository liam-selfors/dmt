# hotdocs-criterion: sha256:68e80bd927ff59947c2b6b9837f6a3452fa170379772ae6ed27e39071d327eee
"""AC-COMP-007: primary key resolution, naming, nullability, E214 and E212.

Covers: R-COMP-007
"""
import importlib.util
import sys
from pathlib import Path

import pytest

import model_compiler


PACKAGE = "shop"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency(slug):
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
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _escape(segment):
    return str(segment).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [0]

    def walk(value, pointer):
        counter[0] += 1
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, pointer + "/" + _escape(key))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, pointer + "/" + str(index))

    walk(data, "")
    return positions


def _project(tmp_path):
    project_config = _dependency("project-config")
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + PACKAGE + "\nconfig-version: 1\n", encoding="utf-8"
    )
    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name=PACKAGE,
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "main"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "main"
    return project, target, project_dir


def _doc(project_dir, file_name, entities):
    loader = _dependency("model-file-loader")
    rel_path = "models/" + file_name
    ref = loader.ModelFileRef(
        package=PACKAGE,
        path=str(project_dir / "models" / file_name),
        rel_path=rel_path,
        model_path="models",
        rel_dir="",
    )
    data = {"version": 1, "entities": entities}
    return loader.RawDocument(ref=ref, data=data, positions=_positions(data))


def _compile(tmp_path, file_name, entities):
    project, target, project_dir = _project(tmp_path)
    doc = _doc(project_dir, file_name, entities)
    return model_compiler.compile_documents([doc], project, target)


def _entity_a():
    return {
        "name": "a",
        "columns": [
            {"name": "id", "type": "integer", "primary_key": True},
            {"name": "label", "type": "string"},
        ],
    }


def _entity_b():
    return {
        "name": "b",
        "columns": [
            {"name": "x", "type": "integer"},
            {"name": "y", "type": "integer"},
            {"name": "z", "type": "string"},
        ],
        "primary_key": {"columns": ["x", "y"], "name": "pk_bee"},
    }


def _entity_c():
    return {
        "name": "c",
        "columns": [
            {"name": "id", "type": "integer", "primary_key": True},
            {"name": "other", "type": "integer"},
        ],
        "primary_key": ["id"],
    }


def _entity_d_column_level():
    return {
        "name": "d",
        "columns": [
            {"name": "k", "type": "integer", "primary_key": True, "nullable": True},
            {"name": "v", "type": "string"},
        ],
    }


def _entity_d_entity_level():
    return {
        "name": "d",
        "columns": [
            {"name": "k", "type": "integer", "nullable": True},
            {"name": "v", "type": "string"},
        ],
        "primary_key": ["k"],
    }


def _error_codes(result):
    return [
        field(d, "code")
        for d in field(result, "diagnostics")
        if field(d, "severity") == "error"
    ]


def _describe(result):
    return [str(d) for d in field(result, "diagnostics")]


def _column(node, name):
    for column in field(node, "columns"):
        if field(column, "name") == name:
            return column
    raise AssertionError("column " + repr(name) + " not found")


def test_column_level_and_long_form_primary_keys(tmp_path):
    result = _compile(tmp_path, "ab.yml", [_entity_a(), _entity_b()])

    assert _error_codes(result) == [], _describe(result)
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")

    node_a = nodes["entity." + PACKAGE + ".a"]
    pk_a = field(node_a, "primary_key")
    assert pk_a is not None
    assert field(pk_a, "name") == "pk_a"
    assert list(field(pk_a, "columns")) == ["id"]
    assert field(_column(node_a, "id"), "nullable") is False

    node_b = nodes["entity." + PACKAGE + ".b"]
    pk_b = field(node_b, "primary_key")
    assert pk_b is not None
    assert field(pk_b, "name") == "pk_bee"
    assert list(field(pk_b, "columns")) == ["x", "y"]
    assert field(_column(node_b, "x"), "nullable") is False
    assert field(_column(node_b, "y"), "nullable") is False


def test_both_primary_key_forms_is_e214(tmp_path):
    result = _compile(tmp_path, "c.yml", [_entity_c()])

    assert "E214" in _error_codes(result), _describe(result)
    assert field(result, "manifest") is None


@pytest.mark.parametrize(
    "entity_factory", [_entity_d_column_level, _entity_d_entity_level]
)
def test_explicitly_nullable_key_column_is_e212(tmp_path, entity_factory):
    result = _compile(tmp_path, "d.yml", [entity_factory()])

    assert "E212" in _error_codes(result), _describe(result)
    assert field(result, "manifest") is None


def test_all_four_entities_together_report_e214_and_e212(tmp_path):
    result = _compile(
        tmp_path,
        "all.yml",
        [_entity_a(), _entity_b(), _entity_c(), _entity_d_column_level()],
    )

    codes = _error_codes(result)
    assert "E214" in codes, _describe(result)
    assert "E212" in codes, _describe(result)
    assert field(result, "manifest") is None