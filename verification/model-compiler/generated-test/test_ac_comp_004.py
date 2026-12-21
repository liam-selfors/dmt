# hotdocs-criterion: sha256:ca4f6ea2b1cd2019df62adf9ce0083a9e3d102c66f12cb81629bbae21227c0e5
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
    existing = sys.modules.get(module_name)
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _escape(seg):
    return str(seg).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [0]

    def walk(value, pointer):
        counter[0] += 1
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _configs(tmp_path):
    pc = _dep("project-config")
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


def _doc(tmp_path, data):
    mfl = _dep("model-file-loader")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(tmp_path / "models" / "customer.yml"),
        rel_path="models/customer.yml",
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(ref=ref, data=data, positions=_positions(data))


def _data(with_nope):
    columns = [
        {"name": "id", "type": "bigint"},
        {"name": "email", "domain": "email"},
        {"name": "backup_email", "domain": "email", "classification": "confidential"},
    ]
    if with_nope:
        columns.append({"name": "other", "domain": "nope"})
    return {
        "version": 1,
        "domains": [
            {
                "name": "email",
                "type": "string(320)",
                "classification": "pii",
                "checks": ["{column} like '%@%'"],
            }
        ],
        "entities": [{"name": "customer", "columns": columns}],
    }


def _repo_root():
    return str(_gen_dir().parent)


def test_ac_comp_004_domain_resolution(tmp_path):
    project, target = _configs(tmp_path)
    doc = _doc(tmp_path, _data(with_nope=False))
    result = model_compiler.compile_documents([doc], project, target, repo_root=_repo_root())

    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    customer = None
    for uid, node in nodes.items():
        if field(node, "name") == "customer":
            customer = node
    assert customer is not None

    cols = {field(c, "name"): c for c in field(customer, "columns")}
    email = cols["email"]
    backup = cols["backup_email"]
    assert field(email, "type") == "string(320)"
    assert field(email, "classification") == "pii"
    assert field(backup, "type") == "string(320)"
    assert field(backup, "classification") == "confidential"

    checks = {field(c, "name"): field(c, "expression") for c in field(customer, "checks")}
    assert "ck_customer_email_1" in checks, checks
    assert checks["ck_customer_email_1"] == "email like '%@%'"


def test_ac_comp_004_unknown_domain_is_e203(tmp_path):
    project, target = _configs(tmp_path)
    doc = _doc(tmp_path, _data(with_nope=True))
    result = model_compiler.compile_documents([doc], project, target, repo_root=_repo_root())

    diags = field(result, "diagnostics")
    e203 = [d for d in diags if field(d, "code") == "E203"]
    assert e203, [str(d) for d in diags]
    assert any("nope" in field(d, "message") for d in e203), [str(d) for d in e203]
    assert all(field(d, "severity") == "error" for d in e203)
    assert field(result, "manifest") is None