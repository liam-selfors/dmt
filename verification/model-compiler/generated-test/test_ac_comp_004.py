# hotdocs-criterion: sha256:39e028afc12b0e4ecc40f06c43c6750a39511493fe3dc9d50b0c28848601fc90
import importlib.util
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


def _load_dep(slug):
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


def _project(tmp_path):
    pc = _load_dep("project-config")
    return pc.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
        profile="shop",
        model_paths=["models"],
        target_path="target",
        packages_install_path="dmt_packages",
        vars={},
        cli_vars={},
        defaults={"schema": "main", "enforcement": "auto",
                  "strict_constraints": False, "audit_schema": "main"},
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _target():
    pc = _load_dep("project-config")
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


CHECK_TEMPLATE = "{" + "column" + "} like '" + "%" + "@" + "%" + "'"


def _doc(tmp_path, with_nope):
    mfl = _load_dep("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    fpath = models / "customer.yml"

    columns = [
        {"name": "email", "domain": "email"},
        {"name": "backup_email", "domain": "email", "classification": "confidential"},
    ]
    if with_nope:
        columns.append({"name": "other", "domain": "nope"})
    data = {
        "version": 1,
        "domains": [
            {"name": "email", "type": "string(320)", "classification": "pii",
             "checks": [CHECK_TEMPLATE]},
        ],
        "entities": [
            {"name": "customer", "columns": columns},
        ],
    }

    lines = [
        "version: 1",
        "domains:",
        "  - name: email",
        "    type: string(320)",
        "    classification: pii",
        "    checks:",
        "      - " + repr(CHECK_TEMPLATE).replace("'", "\"") if False else "      - \"" + CHECK_TEMPLATE + "\"",
        "entities:",
        "  - name: customer",
        "    columns:",
        "      - name: email",
        "        domain: email",
        "      - name: backup_email",
        "        domain: email",
        "        classification: confidential",
    ]
    if with_nope:
        lines += ["      - name: other", "        domain: nope"]
    fpath.write_text("\n".join(lines) + "\n")

    positions = {
        "": 1,
        "/version": 1,
        "/domains": 3,
        "/domains/0": 3,
        "/domains/0/name": 3,
        "/domains/0/type": 4,
        "/domains/0/classification": 5,
        "/domains/0/checks": 7,
        "/domains/0/checks/0": 7,
        "/entities": 9,
        "/entities/0": 9,
        "/entities/0/name": 9,
        "/entities/0/columns": 11,
        "/entities/0/columns/0": 11,
        "/entities/0/columns/0/name": 11,
        "/entities/0/columns/0/domain": 12,
        "/entities/0/columns/1": 13,
        "/entities/0/columns/1/name": 13,
        "/entities/0/columns/1/domain": 14,
        "/entities/0/columns/1/classification": 15,
    }
    if with_nope:
        positions["/entities/0/columns/2"] = 16
        positions["/entities/0/columns/2/name"] = 16
        positions["/entities/0/columns/2/domain"] = 17

    ref = mfl.ModelFileRef(
        package="shop",
        path=str(fpath),
        rel_path="models/customer.yml",
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions=positions)


def test_ac_comp_004_domain_adoption(tmp_path):
    project = _project(tmp_path)
    target = _target()

    result = model_compiler.compile_documents([_doc(tmp_path, False)], project, target)
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True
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
    assert "ck_customer_email_1" in checks
    assert checks["ck_customer_email_1"] == "email like '%@%'"


def test_ac_comp_004_unknown_domain_is_e203(tmp_path):
    project = _project(tmp_path)
    target = _target()

    result = model_compiler.compile_documents([_doc(tmp_path, True)], project, target)
    diags = field(result, "diagnostics")
    e203 = [d for d in diags if field(d, "code") == "E203"]
    assert e203, [str(d) for d in diags]
    assert any("nope" in field(d, "message") for d in e203), [str(d) for d in e203]
    assert all(field(d, "severity") == "error" for d in e203)
    assert field(result, "ok") is False
    assert field(result, "manifest") is None