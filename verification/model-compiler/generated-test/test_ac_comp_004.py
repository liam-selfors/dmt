# hotdocs-criterion: sha256:ca4f6ea2b1cd2019df62adf9ce0083a9e3d102c66f12cb81629bbae21227c0e5
import copy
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


def _dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file:
        try:
            if Path(existing_file).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _escape(segment):
    return str(segment).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [0]

    def walk(value, pointer):
        counter[0] += 1
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for key, item in value.items():
                walk(item, pointer + "/" + _escape(key))
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, pointer + "/" + str(index))

    walk(data, "")
    return positions


def _project(tmp_path):
    project_config = _dependency("project-config")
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


def _document(tmp_path, data):
    loader = _dependency("model-file-loader")
    ref = loader.ModelFileRef(
        package="shop",
        path=str(tmp_path / "models" / "customer.yml"),
        rel_path="models/customer.yml",
        model_path="models",
        rel_dir="",
    )
    return loader.RawDocument(ref=ref, data=data, positions=_positions(data))


def _base_data():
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
                "columns": [
                    {"name": "email", "domain": "email"},
                    {
                        "name": "backup_email",
                        "domain": "email",
                        "classification": "confidential",
                    },
                ],
            }
        ],
    }


def _column(node, name):
    for column in field(node, "columns"):
        if field(column, "name") == name:
            return column
    raise AssertionError("column " + repr(name) + " not found")


def test_ac_comp_004_domain_values_are_adopted(tmp_path):
    project, target = _project(tmp_path)
    doc = _document(tmp_path, _base_data())

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = list(field(result, "diagnostics"))
    errors = [d for d in diagnostics if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.customer"]

    email = _column(node, "email")
    assert field(email, "type") == "string(320)"
    assert field(email, "classification") == "pii"

    backup = _column(node, "backup_email")
    assert field(backup, "classification") == "confidential"

    checks = {field(c, "name"): field(c, "expression") for c in field(node, "checks")}
    assert "ck_customer_email_1" in checks
    assert checks["ck_customer_email_1"] == "email like '%@%'"


def test_ac_comp_004_unknown_domain_is_e203(tmp_path):
    project, target = _project(tmp_path)
    data = copy.deepcopy(_base_data())
    data["entities"][0]["columns"].append({"name": "mystery", "domain": "nope"})
    doc = _document(tmp_path, data)

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = list(field(result, "diagnostics"))
    e203 = [d for d in diagnostics if field(d, "code") == "E203"]
    assert e203, [str(d) for d in diagnostics]
    assert any("nope" in field(d, "message") for d in e203), [str(d) for d in e203]
    assert all(field(d, "severity") == "error" for d in e203)
    assert field(result, "manifest") is None