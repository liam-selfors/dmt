# hotdocs-criterion: sha256:39e028afc12b0e4ecc40f06c43c6750a39511493fe3dc9d50b0c28848601fc90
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _setup(tmp_path, with_bad_domain):
    project_config = _dep("project-config")
    model_file_loader = _dep("model-file-loader")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")

    lines = [
        "version: 1",
        "domains:",
        "  - name: email",
        "    type: string(320)",
        "    classification: pii",
        "    checks:",
        "      - " + "\"" + "{column} like '%@%'" + "\"",
        "entities:",
        "  - name: customer",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "      - name: email",
        "        domain: email",
        "      - name: backup_email",
        "        domain: email",
        "        classification: confidential",
    ]
    if with_bad_domain:
        lines += [
            "      - name: other",
            "        domain: nope",
        ]
    (project_dir / "models" / "customer.yml").write_text("\n".join(lines) + "\n")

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
    docs = model_file_loader.load_all(project, target=target)
    return docs, project, target


def test_domain_adoption_and_checks(tmp_path):
    docs, project, target = _setup(tmp_path, with_bad_domain=False)
    result = model_compiler.compile_documents(docs, project, target)
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.customer"]
    cols = {field(c, "name"): c for c in field(node, "columns")}

    email = cols["email"]
    assert field(email, "type") == "string(320)"
    assert field(email, "classification") == "pii"

    backup = cols["backup_email"]
    assert field(backup, "type") == "string(320)"
    assert field(backup, "classification") == "confidential"

    checks = {field(c, "name"): field(c, "expression") for c in field(node, "checks")}
    assert "ck_customer_email_1" in checks, checks
    assert checks["ck_customer_email_1"] == "email like '%@%'"


def test_unknown_domain_is_e203(tmp_path):
    docs, project, target = _setup(tmp_path, with_bad_domain=True)
    result = model_compiler.compile_documents(docs, project, target)
    diags = field(result, "diagnostics")
    e203 = [d for d in diags if field(d, "code") == "E203"]
    assert e203, [str(d) for d in diags]
    assert any("nope" in field(d, "message") for d in e203), [str(d) for d in e203]
    assert all(field(d, "severity") == "error" for d in e203)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None