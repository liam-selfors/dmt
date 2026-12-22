# hotdocs-criterion: sha256:9bc3df3db324a0092e08606fe68075ff119796388ed0c4cb5f66f9894133f704
import importlib.util
import json
import os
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
    return next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _write_project(tmp_path, entities_yaml):
    proj = tmp_path / "proj"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "models" / "orders.yml").write_text(
        "version: 1\n" + "entities:\n" + entities_yaml
    )
    return proj


def _entity_yaml(name, expression):
    return (
        "  - name: " + name + "\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: amount\n"
        + "        type: decimal(18,2)\n"
        + "      - name: status\n"
        + "        type: string\n"
        + "    checks:\n"
        + "      - expression: " + json.dumps(expression) + "\n"
    )


def _compile(tmp_path, entities_yaml):
    project_config = load_dependency("project-config")
    loader = load_dependency("model-file-loader")
    proj = _write_project(tmp_path, entities_yaml)
    project = project_config.load_project(str(proj))
    defaults = field(project, "defaults")
    if isinstance(defaults, dict):
        if defaults.get("schema") is None:
            defaults["schema"] = "main"
        if defaults.get("audit_schema") is None:
            defaults["audit_schema"] = "main"
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": os.path.join(str(tmp_path), "dev.duckdb")},
    )
    docs = loader.load_all(project, target=target)
    return model_compiler.compile_documents(docs, project, target)


GOOD = "amount >= 0 and status in ('a', 'b')"
UNKNOWN_COL = "amout > 0"
BAD_PARSE = "amount >>> 1 ((("


def test_good_check_alone_is_accepted(tmp_path):
    result = _compile(tmp_path, _entity_yaml("good", GOOD))
    errors = [d for d in field(result, "diagnostics") if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None
    node = field(manifest, "nodes")["entity.shop.good"]
    exprs = [field(c, "expression") for c in field(node, "checks")]
    assert len(exprs) == 1


def test_checks_e211_and_e216(tmp_path):
    entities = (
        _entity_yaml("good", GOOD)
        + _entity_yaml("typo", UNKNOWN_COL)
        + _entity_yaml("broken", BAD_PARSE)
    )
    result = _compile(tmp_path, entities)
    diags = list(field(result, "diagnostics"))
    errors = [d for d in diags if field(d, "severity") == "error"]
    rendered = [str(d) for d in diags]

    assert field(result, "ok") is False
    assert field(result, "manifest") is None

    # The first check is accepted: no error attributed to it.
    good_errors = [d for d in errors if field(d, "node") == "entity.shop.good"]
    assert good_errors == [], rendered
    for d in errors:
        msg = field(d, "message")
        if field(d, "code") == "E211":
            assert "status" not in msg or "amout" in msg, rendered

    # The second gives E211 naming amout.
    e211 = [d for d in errors if field(d, "code") == "E211"]
    assert e211, rendered
    assert any("amout" in field(d, "message") for d in e211), rendered
    typo_e211 = [d for d in e211 if "amout" in field(d, "message")]
    assert all(field(d, "node") in (None, "entity.shop.typo") for d in typo_e211), rendered

    # The third gives E216.
    e216 = [d for d in errors if field(d, "code") == "E216"]
    assert e216, rendered
    assert all(field(d, "node") in (None, "entity.shop.broken") for d in e216), rendered