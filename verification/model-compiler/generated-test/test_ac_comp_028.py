# hotdocs-criterion: sha256:ae4d2dfc8afb8f0c6696cb87f6d8c952da4afccf830b6ef05c54dfe909869b60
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _default_sql(col):
    if isinstance(col, dict):
        return col.get("default_sql", False)
    return getattr(col, "default_sql", False)


def _setup(tmp_path, columns_yaml):
    project_config = _dep("project-config")
    loader = _dep("model-file-loader")

    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    model_text = (
        "version: 1\n"
        "entities:\n"
        "  - name: t\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        + columns_yaml
    )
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
    defaults = field(project, "defaults")
    if isinstance(defaults, dict):
        if defaults.get("schema") is None:
            defaults["schema"] = "main"
        if defaults.get("audit_schema") is None:
            defaults["audit_schema"] = "main"

    refs = loader.discover(project)
    refs = [r for r in refs if field(r, "rel_path").endswith("t.yml")]
    assert len(refs) == 1
    doc = loader.load_file(refs[0], project, target=target)
    return project, target, doc


VALID_COLUMNS = (
    "      - name: c_zero\n"
    "        type: integer\n"
    "        default: 0\n"
    "      - name: c_dec\n"
    "        type: decimal(18,4)\n"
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

BAD_COLUMNS = (
    "      - name: c_yes\n"
    "        type: boolean\n"
    "        default: yes\n"
    "      - name: c_thousand\n"
    "        type: integer\n"
    "        default: 1_000\n"
)


def test_ac_comp_028_valid_defaults_keep_source_text(tmp_path):
    project, target, doc = _setup(tmp_path, VALID_COLUMNS)
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True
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
        assert name in cols, name
        col = cols[name]
        assert field(col, "default") == text, (name, field(col, "default"))
        assert _default_sql(col) is False, name


def test_ac_comp_028_yes_and_underscore_number_are_e215(tmp_path):
    project, target, doc = _setup(tmp_path, VALID_COLUMNS + BAD_COLUMNS)
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    e215 = [d for d in diags if field(d, "code") == "E215"]

    yes_diags = [d for d in e215 if "c_yes" in field(d, "message")]
    assert yes_diags, [str(d) for d in diags]
    assert any(
        "which YAML reads as a boolean; quote it" in field(d, "message") for d in yes_diags
    ), [field(d, "message") for d in yes_diags]
    assert all(field(d, "severity") == "error" for d in yes_diags)

    thousand_diags = [d for d in e215 if "c_thousand" in field(d, "message")]
    assert thousand_diags, [str(d) for d in diags]
    assert all(field(d, "severity") == "error" for d in thousand_diags)

    for name in ("c_zero", "c_dec", "c_exp", "c_true", "c_false"):
        assert not [d for d in e215 if (name + " ") in field(d, "message")], name

    assert field(result, "ok") is False
    assert field(result, "manifest") is None