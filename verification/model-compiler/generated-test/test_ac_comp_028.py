# hotdocs-criterion: sha256:a4ec28e3fc306094bd8a78991a95af0f59bc7e62bb10ffebccf352824f1804e5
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


def opt_field(value, name, default=None):
    if isinstance(value, dict):
        return value.get(name, default)
    return getattr(value, name, default)


def _gen_dir():
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _setup(tmp_path, model_text):
    project_config = _load_dep("project-config")
    loader = _load_dep("model-file-loader")
    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "models" / "t.yml").write_text(model_text)
    project = project_config.load_project(str(proj))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    refs = loader.discover(project)
    ref = next(r for r in refs if field(r, "rel_path").endswith("t.yml"))
    doc = loader.load_file(ref, project, target=target)
    return doc, project, target


VALID_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: t\n"
    "    columns:\n"
    "      - name: c_zero\n"
    "        type: integer\n"
    "        default: 0\n"
    "      - name: c_dec\n"
    "        type: decimal(10,2)\n"
    "        default: 0.10\n"
    "      - name: c_exp\n"
    "        type: float64\n"
    "        default: 1e-7\n"
    "      - name: c_true\n"
    "        type: boolean\n"
    "        default: TRUE\n"
    "      - name: c_false\n"
    "        type: boolean\n"
    "        default: false\n"
)

BAD_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: t\n"
    "    columns:\n"
    "      - name: col_yes\n"
    "        type: boolean\n"
    "        default: yes\n"
    "      - name: col_sep\n"
    "        type: integer\n"
    "        default: 1_000\n"
)


def test_numeric_and_boolean_defaults_keep_source_text(tmp_path):
    doc, project, target = _setup(tmp_path, VALID_MODEL)
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.t"]
    cols = {field(c, "name"): c for c in field(node, "columns")}
    expected = {
        "c_zero": "0",
        "c_dec": "0.10",
        "c_exp": "1e-7",
        "c_true": "true",
        "c_false": "false",
    }
    for name, text in expected.items():
        col = cols[name]
        assert field(col, "default") == text, (name, field(col, "default"))
        assert opt_field(col, "default_sql", False) is False, name


def test_yes_and_underscore_number_give_e215(tmp_path):
    doc, project, target = _setup(tmp_path, BAD_MODEL)
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    e215 = [d for d in diags if field(d, "code") == "E215"]
    yes_diags = [d for d in e215 if "col_yes" in field(d, "message")]
    assert yes_diags, [str(d) for d in diags]
    assert any(
        "which YAML reads as a boolean; quote it" in field(d, "message") for d in yes_diags
    ), [field(d, "message") for d in yes_diags]
    sep_diags = [d for d in e215 if "col_sep" in field(d, "message")]
    assert sep_diags, [str(d) for d in diags]
    assert field(result, "manifest") is None