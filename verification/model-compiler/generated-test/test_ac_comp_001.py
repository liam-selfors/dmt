# hotdocs-criterion: sha256:6a8feb4b296e4d69dd08e86b4ffb67ed1079a1dbea0f3ef7756c59a23b96c2af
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


def _load_dep(slug):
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


BAD_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: bad\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "        nullable: \"yes\"\n"
)
BAD_POSITIONS = {
    "": 1,
    "/version": 1,
    "/entities": 3,
    "/entities/0": 3,
    "/entities/0/name": 3,
    "/entities/0/columns": 5,
    "/entities/0/columns/0": 5,
    "/entities/0/columns/0/name": 5,
    "/entities/0/columns/0/type": 6,
    "/entities/0/columns/0/nullable": 7,
}
NULLABLE_LINE = 7

GOOD_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
)
GOOD_POSITIONS = {
    "": 1,
    "/version": 1,
    "/entities": 3,
    "/entities/0": 3,
    "/entities/0/name": 3,
    "/entities/0/columns": 5,
    "/entities/0/columns/0": 5,
    "/entities/0/columns/0/name": 5,
    "/entities/0/columns/0/type": 6,
    "/entities/0/columns/0/primary_key": 7,
}


def test_ac_comp_001(tmp_path):
    loader = _load_dep("model-file-loader")
    pconf = _load_dep("project-config")

    project_dir = tmp_path / "proj"
    models = project_dir / "models"
    models.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    bad_path = models / "bad.yml"
    good_path = models / "customer.yml"
    bad_path.write_text(BAD_YAML)
    good_path.write_text(GOOD_YAML)

    project = pconf.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir),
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
    target = pconf.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )

    bad_ref = loader.ModelFileRef(
        package="shop",
        path=str(bad_path),
        rel_path="models/bad.yml",
        model_path="models",
        rel_dir="",
    )
    good_ref = loader.ModelFileRef(
        package="shop",
        path=str(good_path),
        rel_path="models/customer.yml",
        model_path="models",
        rel_dir="",
    )
    bad_doc = loader.RawDocument(
        ref=bad_ref,
        data={
            "version": 1,
            "entities": [
                {"name": "bad", "columns": [{"name": "id", "type": "integer", "nullable": "yes"}]}
            ],
        },
        positions=dict(BAD_POSITIONS),
    )
    good_doc = loader.RawDocument(
        ref=good_ref,
        data={
            "version": 1,
            "entities": [
                {
                    "name": "customer",
                    "columns": [{"name": "customer_id", "type": "bigint", "primary_key": True}],
                }
            ],
        },
        positions=dict(GOOD_POSITIONS),
    )

    result = model_compiler.compile_documents([bad_doc, good_doc], project, target)

    ok = result["ok"] if isinstance(result, dict) else result.ok
    assert ok is False

    diagnostics = list(field(result, "diagnostics"))
    e102 = [d for d in diagnostics if field(d, "code") == "E102"]
    assert len(e102) == 1, [str(d) for d in diagnostics]
    d = e102[0]
    assert field(d, "severity") == "error"
    assert field(d, "path") == "models/bad.yml"
    assert field(d, "line") == NULLABLE_LINE

    good_diags = [x for x in diagnostics if field(x, "path") == "models/customer.yml"]
    assert good_diags == [], [str(x) for x in good_diags]