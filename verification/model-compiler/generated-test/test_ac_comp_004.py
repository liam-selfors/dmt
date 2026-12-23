# hotdocs-criterion: sha256:b01f43c2c3793c521e31f0a916689f8ec202923d1fd6d87301285061ce6ba1e3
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


def _configs(tmp_path):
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


def _doc(tmp_path, data, positions):
    mfl = _load_dep("model-file-loader")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(tmp_path / "models" / "customer.yml"),
        rel_path="models/customer.yml",
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions=positions)


def _base_data(extra_entities=()):
    data = {
        "version": 1,
        "domains": [
            {
                "name": "email",
                "type": "string(320)",
                "classification": "pii",
                "checks": ["{column} like '%@%'"],
            }
        ],
        "entities": [
            {
                "name": "customer",
                "columns": [
                    {"name": "email", "domain": "email"},
                    {
                        "name": "backup_email",
                        "domain": "email",
                        "classification": "confidential",
                    },
                ],
            }
        ]
        + list(extra_entities),
    }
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
    if extra_entities:
        positions.update(
            {
                "/entities/1": 16,
                "/entities/1/name": 16,
                "/entities/1/columns": 18,
                "/entities/1/columns/0": 18,
                "/entities/1/columns/0/name": 18,
                "/entities/1/columns/0/domain": 19,
            }
        )
    return data, positions


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def test_domain_adoption_and_checks(tmp_path):
    project, target = _configs(tmp_path)
    data, positions = _base_data()
    doc = _doc(tmp_path, data, positions)

    result = model_compiler.compile_documents([doc], project, target)

    assert "E203" not in _codes(result), [str(d) for d in field(result, "diagnostics")]
    assert result.ok, [str(d) for d in field(result, "diagnostics")]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.customer"]
    columns = {field(c, "name"): c for c in field(node, "columns")}

    email = columns["email"]
    assert field(email, "type") == "string(320)"
    assert field(email, "classification") == "pii"

    backup = columns["backup_email"]
    assert field(backup, "type") == "string(320)"
    assert field(backup, "classification") == "confidential"

    checks = {field(c, "name"): c for c in field(node, "checks")}
    assert "ck_customer_email_1" in checks, list(checks)
    assert field(checks["ck_customer_email_1"], "expression") == "email like '%@%'"


def test_unknown_domain_is_e203(tmp_path):
    project, target = _configs(tmp_path)
    extra = {"name": "other", "columns": [{"name": "x", "domain": "nope"}]}
    data, positions = _base_data([extra])
    doc = _doc(tmp_path, data, positions)

    result = model_compiler.compile_documents([doc], project, target)

    diags = field(result, "diagnostics")
    e203 = [d for d in diags if field(d, "code") == "E203"]
    assert e203, [str(d) for d in diags]
    assert field(e203[0], "severity") == "error"
    assert not result.ok
    assert field(result, "manifest") is None