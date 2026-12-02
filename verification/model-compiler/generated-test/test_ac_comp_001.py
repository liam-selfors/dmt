# hotdocs-criterion: sha256:0966cafcf93b8e931df63e0b5e811d4eb7f6a08848c60b1c2637d7d016ffb277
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


BAD_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "        nullable: \"yes\"\n"
)

GOOD_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
)

NULLABLE_LINE = 7


def test_ac_comp_001_e102_for_invalid_doc_only(tmp_path):
    loader = _load_dep("model-file-loader")
    project_config = _load_dep("project-config")

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    bad_path = models_dir / "bad.yml"
    good_path = models_dir / "customer.yml"
    bad_path.write_text(BAD_YAML)
    good_path.write_text(GOOD_YAML)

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
                {
                    "name": "orders",
                    "columns": [
                        {"name": "id", "type": "integer", "nullable": "yes"}
                    ],
                }
            ],
        },
        positions={
            "": 1,
            "/version": 1,
            "/entities": 3,
            "/entities/0": 3,
            "/entities/0/name": 3,
            "/entities/0/columns": 5,
            "/entities/0/columns/0": 5,
            "/entities/0/columns/0/name": 5,
            "/entities/0/columns/0/type": 6,
            "/entities/0/columns/0/nullable": NULLABLE_LINE,
        },
    )
    good_doc = loader.RawDocument(
        ref=good_ref,
        data={
            "version": 1,
            "entities": [
                {
                    "name": "customer",
                    "columns": [{"name": "customer_id", "type": "bigint"}],
                }
            ],
        },
        positions={
            "": 1,
            "/version": 1,
            "/entities": 3,
            "/entities/0": 3,
            "/entities/0/name": 3,
            "/entities/0/columns": 5,
            "/entities/0/columns/0": 5,
            "/entities/0/columns/0/name": 5,
            "/entities/0/columns/0/type": 6,
        },
    )

    project = project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir.resolve()),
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

    result = model_compiler.compile_documents([bad_doc, good_doc], project, target)

    assert field(result, "ok") is False
    assert field(result, "manifest") is None

    diagnostics = list(field(result, "diagnostics"))
    e102 = [d for d in diagnostics if field(d, "code") == "E102"]
    assert len(e102) == 1, [str(d) for d in diagnostics]
    diag = e102[0]
    assert field(diag, "severity") == "error"
    assert field(diag, "path") == "models/bad.yml"
    assert field(diag, "line") == NULLABLE_LINE

    good_diags = [d for d in diagnostics if field(d, "path") == "models/customer.yml"]
    assert good_diags == [], [str(d) for d in good_diags]