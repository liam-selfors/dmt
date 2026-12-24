# hotdocs-criterion: sha256:53c6031302769a4a055c6c549a627b39599931bfd0c73aa6fc23f0e0cba7c51e
import importlib.util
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
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _setup(tmp_path, model_text):
    project_config = _dep("project-config")
    loader = _dep("model-file-loader")
    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    model_path = project_dir / "models" / "t.yml"
    model_path.write_text(model_text)
    project = project_config.load_project(str(project_dir))
    defaults = field(project, "defaults")
    defaults["schema"] = "main"
    defaults["audit_schema"] = "main"
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    ref = loader.ModelFileRef(
        package="shop",
        path=str(model_path.resolve()),
        rel_path="models/t.yml",
        model_path="models",
        rel_dir="",
    )
    doc = loader.load_file(ref, project, target=target)
    return doc, project, target


FULL_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: t\n"
    "    columns:\n"
    "      - name: c_oct\n"
    "        type: integer\n"
    "        default: 010\n"
    "      - name: c_neg\n"
    "        type: integer\n"
    "        default: -007\n"
    "      - name: c_frac\n"
    "        type: decimal(10,2)\n"
    "        default: 00.5\n"
    "      - name: c_zero\n"
    "        type: integer\n"
    "        default: 0\n"
    "      - name: c_half\n"
    "        type: decimal(10,2)\n"
    "        default: 0.5\n"
    "      - name: c_null\n"
    "        type: integer\n"
    "        default: null\n"
)

GOOD_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: t\n"
    "    columns:\n"
    "      - name: c_zero\n"
    "        type: integer\n"
    "        default: 0\n"
    "      - name: c_half\n"
    "        type: decimal(10,2)\n"
    "        default: 0.5\n"
    "      - name: c_null\n"
    "        type: integer\n"
    "        default: null\n"
)


def test_ac_comp_031_leading_zero_defaults_refused(tmp_path):
    doc, project, target = _setup(tmp_path, FULL_MODEL)
    result = model_compiler.compile_documents([doc], project, target)
    diags = list(field(result, "diagnostics"))
    e215 = [d for d in diags if field(d, "code") == "E215"]
    phrase = "whose leading zero YAML may read as octal"

    for col, text in (("c_oct", "010"), ("c_neg", "-007"), ("c_frac", "00.5")):
        matching = [
            d for d in e215
            if ("column " + col + " ") in field(d, "message")
            and ("has the default " + text) in field(d, "message")
        ]
        assert matching, (col, [field(d, "message") for d in diags])
        assert any(phrase in field(d, "message") for d in matching), [field(d, "message") for d in matching]
        if col == "c_oct":
            assert any("write it without the zero (10)" in field(d, "message") for d in matching), [
                field(d, "message") for d in matching
            ]

    for col in ("c_zero", "c_half", "c_null"):
        assert not any(("column " + col + " ") in field(d, "message") for d in diags), [
            field(d, "message") for d in diags
        ]


def test_ac_comp_031_valid_and_null_defaults_compile(tmp_path):
    doc, project, target = _setup(tmp_path, GOOD_MODEL)
    result = model_compiler.compile_documents([doc], project, target)
    diags = list(field(result, "diagnostics"))
    assert diags == [], [str(d) for d in diags]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.t"]
    cols = {field(c, "name"): c for c in field(node, "columns")}

    assert field(cols["c_zero"], "default") == "0"
    assert field(cols["c_half"], "default") == "0.5"
    null_col = cols["c_null"]
    assert field(null_col, "default") is None
    if isinstance(null_col, dict):
        assert null_col.get("default_sql", False) is False
    else:
        assert getattr(null_col, "default_sql", False) is False