# hotdocs-criterion: sha256:c485ec0b15895dbf231e338fd70729d1a81a134afb20cc96e87ea0d4f425e864
"""AC-COMP-015: check expressions are parsed with sqlglot; unknown columns
give E211, unparsable expressions give a one-line E216."""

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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _positions(data):
    positions = {}
    counter = [0]

    def esc(key):
        return str(key).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        counter[0] += 1
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _project(tmp_path):
    pc = _load_dep("project-config")
    project = pc.ProjectConfig(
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
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )
    target = pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return project, target


def _doc(tmp_path, checks):
    mfl = _load_dep("model-file-loader")
    data = {
        "version": 1,
        "entities": [
            {
                "name": "orders",
                "columns": [
                    {"name": "amount", "type": "integer"},
                    {"name": "status", "type": "string"},
                ],
                "checks": checks,
            }
        ],
    }
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    file_path = models / "orders.yml"
    file_path.write_text("version: 1\n")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions=_positions(data))


GOOD = "amount >= 0 and status in ('a', 'b')"
UNKNOWN = "amout > 0"
BAD = "amount >>> 1 ((("


def _compile(tmp_path, checks):
    project, target = _project(tmp_path)
    doc = _doc(tmp_path, checks)
    return model_compiler.compile_documents([doc], project, target)


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def test_valid_check_is_accepted(tmp_path):
    result = _compile(tmp_path, [{"name": "ck_good", "expression": GOOD}])
    errors = [
        d for d in field(result, "diagnostics") if field(d, "severity") == "error"
    ]
    assert errors == [], [str(d) for d in errors]
    assert result.ok is True
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    checks = field(node, "checks")
    names = [field(c, "name") for c in checks]
    assert "ck_good" in names
    expr = [field(c, "expression") for c in checks if field(c, "name") == "ck_good"][0]
    assert expr == GOOD


def test_unknown_column_gives_e211_naming_it(tmp_path):
    result = _compile(tmp_path, [{"name": "ck_unknown", "expression": UNKNOWN}])
    assert result.ok is False
    assert field(result, "manifest") is None
    e211 = [d for d in field(result, "diagnostics") if field(d, "code") == "E211"]
    assert e211, [str(d) for d in field(result, "diagnostics")]
    assert any("amout" in field(d, "message") for d in e211)
    assert all(field(d, "severity") == "error" for d in e211)
    assert "E216" not in _codes(result)


def test_unparsable_check_gives_one_line_e216(tmp_path):
    result = _compile(tmp_path, [{"name": "ck_bad", "expression": BAD}])
    assert result.ok is False
    assert field(result, "manifest") is None
    e216 = [d for d in field(result, "diagnostics") if field(d, "code") == "E216"]
    assert len(e216) == 1, [str(d) for d in field(result, "diagnostics")]
    diag = e216[0]
    assert field(diag, "severity") == "error"
    message = field(diag, "message")
    assert message.startswith("check ck_bad of ")
    assert message.endswith(" is not valid SQL: " + BAD)
    assert "orders" in message
    assert "\n" not in message
    assert "\x1b" not in message


def test_all_three_together(tmp_path):
    result = _compile(
        tmp_path,
        [
            {"name": "ck_good", "expression": GOOD},
            {"name": "ck_unknown", "expression": UNKNOWN},
            {"name": "ck_bad", "expression": BAD},
        ],
    )
    assert result.ok is False
    diags = field(result, "diagnostics")
    codes = _codes(result)
    assert "E211" in codes
    assert "E216" in codes
    e211 = [d for d in diags if field(d, "code") == "E211"]
    assert any("amout" in field(d, "message") for d in e211)
    e216 = [d for d in diags if field(d, "code") == "E216"]
    assert any(
        field(d, "message").endswith(" is not valid SQL: " + BAD) for d in e216
    )
    # The valid check draws no diagnostic.
    assert not any("ck_good" in field(d, "message") for d in diags)
    assert not any(GOOD in field(d, "message") for d in diags)