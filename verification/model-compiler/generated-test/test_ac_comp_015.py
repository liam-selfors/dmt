# hotdocs-criterion: sha256:c5821fd9e6c9af2fb528c5a6419b4be9b4613f1153782075fc75e86736615126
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


def _configs(tmp_path):
    project_config = _dep("project-config")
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
            "constraint_validation": "immediate",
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


def _doc(tmp_path, checks):
    _dep("project-config")
    loader = _dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    file_path = models / "orders.yml"
    file_path.write_text("version: 1\n", encoding="utf-8")
    data = {
        "version": 1,
        "entities": [
            {
                "name": "orders",
                "columns": [
                    {"name": "amount", "type": "decimal(18,2)"},
                    {"name": "status", "type": "string"},
                ],
                "checks": [{"expression": e} for e in checks],
            }
        ],
    }
    ref = loader.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    return loader.RawDocument(ref=ref, data=data, positions=_positions(data))


GOOD = "amount >= 0 and status in ('a', 'b')"
TYPO = "amout > 0"
BROKEN = "amount >>> 1 ((("


def test_valid_check_is_accepted(tmp_path):
    project, target = _configs(tmp_path)
    doc = _doc(tmp_path, [GOOD])
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    codes = [field(d, "code") for d in diags]
    assert "E211" not in codes, [str(d) for d in diags]
    assert "E216" not in codes, [str(d) for d in diags]
    assert field(result, "manifest") is not None, [str(d) for d in diags]
    node = field(field(result, "manifest"), "nodes")["entity.shop.orders"]
    exprs = [field(c, "expression") for c in field(node, "checks")]
    assert GOOD in exprs


def test_unknown_column_and_parse_failure(tmp_path):
    project, target = _configs(tmp_path)
    doc = _doc(tmp_path, [GOOD, TYPO, BROKEN])
    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    rendered = [str(d) for d in diags]

    e211 = [d for d in diags if field(d, "code") == "E211"]
    e216 = [d for d in diags if field(d, "code") == "E216"]

    assert len(e211) >= 1, rendered
    assert any("amout" in field(d, "message") for d in e211), rendered
    for d in e211:
        assert field(d, "severity") == "error"
        msg = field(d, "message")
        assert "status" not in msg, rendered

    assert len(e216) >= 1, rendered
    for d in e216:
        assert field(d, "severity") == "error"

    assert field(result, "manifest") is None
    assert not field(result, "ok") if not isinstance(result, dict) else True