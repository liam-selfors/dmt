# hotdocs-criterion: sha256:3997897786593c8cd0481e2f61ffea5609537a0701f7279e502047d1bead4bbb
"""AC-COMP-016: column default literals (E215) and identity type rule (E213).

Given column defaults 0, -1.5, "'it''s'", "CURRENT_TIMESTAMP", "true", "now()"
and a string column with identity true
When compile_documents runs
Then the first five are accepted, "now()" gives E215, and the identity column
gives E213
"""
import importlib.util
import sys
from pathlib import Path

import pytest

import model_compiler


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    for parent in Path(model_compiler.__file__).resolve().parents:
        if parent.name == "gen":
            return parent
    return None


def _dependency(slug):
    """Return the real dependency module, sharing the copy the compiler uses."""
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    path = None
    gen = _gen_dir()
    if gen is not None:
        flat = gen / slug / (module_name + ".py")
        package = gen / slug / module_name / "__init__.py"
        if flat.is_file():
            path = flat
        elif package.is_file():
            path = package
    if existing is not None and path is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    if path is not None:
        return load_module(str(path), module_name)
    if existing is not None:
        return existing
    pytest.fail("cannot locate dependency " + repr(slug))


def _escape(segment):
    return str(segment).replace("~", "~0").replace("/", "~1")


def _positions(data):
    """A JSON Pointer -> 1-based line map for every value, in document order."""
    positions = {}
    counter = [0]

    def walk(value, pointer, own_line):
        positions[pointer] = own_line
        if isinstance(value, dict):
            first = True
            for key, child in value.items():
                if first:
                    line = own_line
                    first = False
                else:
                    counter[0] += 1
                    line = counter[0]
                if isinstance(child, (dict, list)) and child:
                    counter[0] += 1
                    walk(child, pointer + "/" + _escape(key), counter[0])
                else:
                    walk(child, pointer + "/" + _escape(key), line)
        elif isinstance(value, list):
            first = True
            for index, child in enumerate(value):
                if first:
                    line = own_line
                    first = False
                else:
                    counter[0] += 1
                    line = counter[0]
                walk(child, pointer + "/" + str(index), line)

    counter[0] = 1
    walk(data, "", 1)
    return positions


def _project(tmp_path):
    project_config = _dependency("project-config")
    project = project_config.ProjectConfig(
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


def _document(tmp_path, entity_name, columns):
    loader = _dependency("model-file-loader")
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    file_name = entity_name + ".yml"
    ref = loader.ModelFileRef(
        package="shop",
        path=str(models_dir / file_name),
        rel_path="models/" + file_name,
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "entities": [{"name": entity_name, "columns": columns}],
    }
    return loader.RawDocument(ref=ref, data=data, positions=_positions(data))


def _compile(tmp_path, entity_name, columns):
    project, target = _project(tmp_path)
    doc = _document(tmp_path, entity_name, columns)
    return model_compiler.compile_documents([doc], project, target)


def _error_codes(result):
    return [
        field(d, "code")
        for d in field(result, "diagnostics")
        if field(d, "severity") == "error"
    ]


def _all_codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def _describe(result):
    return [str(d) for d in field(result, "diagnostics")]


ACCEPTED_COLUMNS = [
    {"name": "c_int", "type": "integer", "default": "0"},
    {"name": "c_dec", "type": "decimal(10,2)", "default": "-1.5"},
    {"name": "c_str", "type": "string", "default": "'it''s'"},
    {"name": "c_ts", "type": "timestamp", "default": "CURRENT_TIMESTAMP"},
    {"name": "c_bool", "type": "boolean", "default": "true"},
]

NOW_COLUMN = {"name": "c_now", "type": "timestamp", "default": "now()"}
IDENTITY_STRING_COLUMN = {"name": "c_ident", "type": "string", "identity": True}


def _copy(columns):
    return [dict(c) for c in columns]


# --------------------------------------------------------------------------
# tests
# --------------------------------------------------------------------------

def test_first_five_defaults_are_accepted(tmp_path):
    result = _compile(tmp_path, "t_accepted", _copy(ACCEPTED_COLUMNS))
    codes = _all_codes(result)
    assert "E215" not in codes, _describe(result)
    assert "E213" not in codes, _describe(result)
    assert _error_codes(result) == [], _describe(result)
    assert result.ok is True
    assert field(result, "manifest") is not None


@pytest.mark.parametrize("index", range(len(ACCEPTED_COLUMNS)))
def test_each_accepted_default_alone_has_no_e215(tmp_path, index):
    column = dict(ACCEPTED_COLUMNS[index])
    result = _compile(tmp_path, "t_single_" + str(index), [column])
    assert "E215" not in _all_codes(result), _describe(result)


def test_now_call_default_gives_e215(tmp_path):
    result = _compile(tmp_path, "t_now", [dict(NOW_COLUMN)])
    codes = _error_codes(result)
    assert "E215" in codes, _describe(result)
    assert "E213" not in codes, _describe(result)
    assert result.ok is False
    assert field(result, "manifest") is None


def test_identity_on_string_column_gives_e213(tmp_path):
    result = _compile(tmp_path, "t_ident", [dict(IDENTITY_STRING_COLUMN)])
    codes = _error_codes(result)
    assert "E213" in codes, _describe(result)
    assert "E215" not in codes, _describe(result)
    assert result.ok is False
    assert field(result, "manifest") is None


def test_all_columns_together(tmp_path):
    columns = _copy(ACCEPTED_COLUMNS) + [dict(NOW_COLUMN), dict(IDENTITY_STRING_COLUMN)]
    result = _compile(tmp_path, "t_all", columns)
    codes = _error_codes(result)
    # only "now()" is rejected as a default; the first five are accepted
    assert codes.count("E215") == 1, _describe(result)
    # only the string identity column is rejected
    assert codes.count("E213") == 1, _describe(result)
    assert result.ok is False
    assert field(result, "manifest") is None