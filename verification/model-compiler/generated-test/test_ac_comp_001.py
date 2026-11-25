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


def _project(project_config, project_dir):
    return project_config.ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(project_dir),
        profile="shop",
        model_paths=["models"],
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


def _target(project_config):
    return project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def test_ac_comp_001_schema_issue_becomes_e102_and_other_documents_still_compile(tmp_path):
    loader = _load_dep("model-file-loader")
    project_config = _load_dep("project-config")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")

    bad_text = (
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        nullable: \"yes\"\n"
    )
    good_text = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
    )
    bad_path = project_dir / "models" / "bad.yml"
    good_path = project_dir / "models" / "customer.yml"
    bad_path.write_text(bad_text)
    good_path.write_text(good_text)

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
                        {"name": "id", "type": "bigint", "nullable": "yes"}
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
            "/entities/0/columns/0/nullable": 7,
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

    nullable_line = loader.line_of(bad_doc, "/entities/0/columns/0/nullable")
    assert nullable_line == 7

    project = _project(project_config, project_dir)
    target = _target(project_config)

    result = model_compiler.compile_documents([bad_doc, good_doc], project, target)

    assert field(result, "ok") is False
    assert field(result, "manifest") is None

    diagnostics = list(field(result, "diagnostics"))
    e102 = [d for d in diagnostics if field(d, "code") == "E102"]
    assert len(e102) == 1, [str(d) for d in diagnostics]
    diag = e102[0]
    assert field(diag, "severity") == "error"
    assert field(diag, "line") == nullable_line
    assert field(diag, "path") == "models/bad.yml"

    good_diags = [d for d in diagnostics if field(d, "path") == "models/customer.yml"]
    assert good_diags == [], [str(d) for d in good_diags]