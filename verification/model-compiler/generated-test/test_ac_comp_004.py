# hotdocs-criterion: sha256:2d1d4bef9fc114e6ff831c22ec4d1fa808ab92580ef17797fedbc8d1022261f1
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path:
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _positions(data):
    positions = {"": 1}
    counter = [1]

    def esc(seg):
        return str(seg).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        if isinstance(value, dict):
            for k, v in value.items():
                counter[0] += 1
                p = pointer + "/" + esc(k)
                positions[p] = counter[0]
                walk(v, p)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                counter[0] += 1
                p = pointer + "/" + str(i)
                positions[p] = counter[0]
                walk(v, p)

    walk(data, "")
    return positions


def _project(tmp_path):
    pc = _dependency("project-config")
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
        postgres={"extensions": []},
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
    mfl = _dependency("model-file-loader")
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    file_path = models / "customer.yml"
    file_path.write_text("version: 1\n")
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(file_path),
        rel_path="models/customer.yml",
        model_path="models",
        rel_dir="",
    )
    return mfl.RawDocument(
        ref=ref, data=data, positions=_positions(data), scalar_texts={}
    )


def _data(with_nope):
    columns = [
        {"name": "customer_id", "type": "bigint"},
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
        "entities": [
            {
                "name": "customer",
                "primary_key": ["customer_id"],
                "columns": columns,
            }
        ],
    }


def test_ac_comp_004_domain_adoption(tmp_path):
    project, target = _project(tmp_path)
    doc = _doc(tmp_path, _data(with_nope=False))

    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    assert field(result, "ok"), [str(d) for d in diags]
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


def test_ac_comp_004_unknown_domain_is_e203(tmp_path):
    project, target = _project(tmp_path)
    doc = _doc(tmp_path, _data(with_nope=True))

    result = model_compiler.compile_documents([doc], project, target)
    diags = field(result, "diagnostics")
    assert not field(result, "ok")
    assert field(result, "manifest") is None
    e203 = [d for d in diags if field(d, "code") == "E203"]
    assert e203, [str(d) for d in diags]
    assert any(field(d, "severity") == "error" for d in e203)
    assert any("nope" in (field(d, "message") or "") for d in e203), [
        str(d) for d in e203
    ]