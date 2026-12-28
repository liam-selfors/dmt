# hotdocs-criterion: sha256:df4c9a75a2910eac88d0e34a91a7d7adeb66e3a391ae76d891b89950618ffa33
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


def _load_dependency(slug):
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


def _project(pc, project_dir):
    return pc.ProjectConfig(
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
        postgres={"extensions": []},
    )


def _target(pc):
    return pc.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def test_ac_comp_001_invalid_document_reports_e102_and_valid_document_is_clean(tmp_path):
    loader = _load_dependency("model-file-loader")
    pc = _load_dependency("project-config")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)

    bad_rel = "models/bad.yml"
    good_rel = "models/customer.yml"

    bad_ref = loader.ModelFileRef(
        package="shop",
        path=str(project_dir / "models" / "bad.yml"),
        rel_path=bad_rel,
        model_path="models",
        rel_dir="",
    )
    good_ref = loader.ModelFileRef(
        package="shop",
        path=str(project_dir / "models" / "customer.yml"),
        rel_path=good_rel,
        model_path="models",
        rel_dir="",
    )

    nullable_line = 7
    bad_doc = loader.RawDocument(
        ref=bad_ref,
        data={
            "version": 1,
            "entities": [
                {
                    "name": "orders",
                    "columns": [
                        {"name": "order_id", "type": "bigint", "nullable": "yes"}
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
            "/entities/0/columns/0/nullable": nullable_line,
        },
        scalar_texts={"/version": "1"},
    )

    good_doc = loader.RawDocument(
        ref=good_ref,
        data={
            "version": 1,
            "entities": [
                {
                    "name": "customer",
                    "columns": [{"name": "customer_id", "type": "bigint"}],
                    "primary_key": ["customer_id"],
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
            "/entities/0/primary_key": 7,
            "/entities/0/primary_key/0": 7,
        },
        scalar_texts={"/version": "1"},
    )

    result = model_compiler.compile_documents(
        [bad_doc, good_doc], _project(pc, project_dir), _target(pc)
    )

    assert result.ok is False
    assert field(result, "manifest") is None

    diagnostics = list(field(result, "diagnostics"))
    e102 = [d for d in diagnostics if field(d, "code") == "E102"]
    assert len(e102) == 1, [str(d) for d in diagnostics]
    diag = e102[0]
    assert field(diag, "severity") == "error"
    assert field(diag, "path") == bad_rel
    assert field(diag, "line") == nullable_line

    good_diags = [d for d in diagnostics if field(d, "path") == good_rel]
    assert good_diags == [], [str(d) for d in good_diags]