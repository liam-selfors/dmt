# hotdocs-criterion: sha256:543b7b1d75a058f34e588f895bc3ac4751c46c8c6d246114fcb87d49655056d3
"""AC-COMP-015: check expressions must parse (E216) and name only entity columns (E211)."""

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


def _setup(tmp_path):
    pc = _dep("project-config")
    mfl = _dep("model-file-loader")
    proj_dir = tmp_path / "proj"
    (proj_dir / "models").mkdir(parents=True)
    (proj_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    project = pc.load_project(str(proj_dir))
    defaults = field(project, "defaults")
    if isinstance(defaults, dict):
        defaults["schema"] = "main"
        defaults["audit_schema"] = "main"
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return mfl, project, target, proj_dir


def _doc(mfl, proj_dir, file_name, entity_name, expression):
    data = {
        "version": 1,
        "entities": [
            {
                "name": entity_name,
                "columns": [
                    {"name": "amount", "type": "decimal(18,2)"},
                    {"name": "status", "type": "string"},
                ],
                "checks": [{"expression": expression}],
            }
        ],
    }
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(proj_dir / "models" / file_name),
        rel_path="models/" + file_name,
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions=_positions(data))


def _errors(result):
    return [d for d in field(result, "diagnostics") if field(d, "severity") == "error"]


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


GOOD = "amount >= 0 and status in ('a', 'b')"
UNKNOWN_COL = "amout > 0"
UNPARSEABLE = "amount >>> 1 ((("


def test_valid_check_is_accepted(tmp_path):
    mfl, project, target, proj_dir = _setup(tmp_path)
    docs = [_doc(mfl, proj_dir, "good.yml", "good", GOOD)]
    result = model_compiler.compile_documents(docs, project, target)
    codes = _codes(result)
    assert "E211" not in codes
    assert "E216" not in codes
    assert _errors(result) == [], [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is True
    assert field(result, "manifest") is not None


def test_unknown_column_gives_e211_naming_it(tmp_path):
    mfl, project, target, proj_dir = _setup(tmp_path)
    docs = [_doc(mfl, proj_dir, "typo.yml", "typo", UNKNOWN_COL)]
    result = model_compiler.compile_documents(docs, project, target)
    e211 = [d for d in field(result, "diagnostics") if field(d, "code") == "E211"]
    assert e211, [str(d) for d in field(result, "diagnostics")]
    assert any("amout" in field(d, "message") for d in e211)
    assert all(field(d, "severity") == "error" for d in e211)
    assert "E216" not in _codes(result)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_unparseable_check_gives_e216(tmp_path):
    mfl, project, target, proj_dir = _setup(tmp_path)
    docs = [_doc(mfl, proj_dir, "broken.yml", "broken", UNPARSEABLE)]
    result = model_compiler.compile_documents(docs, project, target)
    e216 = [d for d in field(result, "diagnostics") if field(d, "code") == "E216"]
    assert e216, [str(d) for d in field(result, "diagnostics")]
    assert all(field(d, "severity") == "error" for d in e216)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_all_three_together(tmp_path):
    mfl, project, target, proj_dir = _setup(tmp_path)
    docs = [
        _doc(mfl, proj_dir, "good.yml", "good", GOOD),
        _doc(mfl, proj_dir, "typo.yml", "typo", UNKNOWN_COL),
        _doc(mfl, proj_dir, "broken.yml", "broken", UNPARSEABLE),
    ]
    result = model_compiler.compile_documents(docs, project, target)
    diags = field(result, "diagnostics")
    e211 = [d for d in diags if field(d, "code") == "E211"]
    e216 = [d for d in diags if field(d, "code") == "E216"]
    assert any("amout" in field(d, "message") for d in e211)
    assert e216
    # The valid check yields neither error.
    for d in e211 + e216:
        node = field(d, "node")
        path = field(d, "path")
        assert node != "entity.shop.good"
        assert path != "models/good.yml"
    assert not any("amount" in field(d, "message") and "amout" not in field(d, "message")
                   for d in e211)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None