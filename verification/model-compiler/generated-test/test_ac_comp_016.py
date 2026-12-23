# hotdocs-criterion: sha256:a6d4c7b18d81c1bb321f44e26898b4cb6e313cd28e9ce75a6233620452bb6c92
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


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


CASES = [
    ("t_zero", {"name": "val", "type": "integer", "default": "0"}),
    ("t_neg", {"name": "val", "type": "decimal(10,2)", "default": "-1.5"}),
    ("t_str", {"name": "val", "type": "string", "default": "'it''s'"}),
    ("t_ts", {"name": "val", "type": "timestamp", "default": "CURRENT_TIMESTAMP"}),
    ("t_bool", {"name": "val", "type": "boolean", "default": "true"}),
    ("t_now", {"name": "val", "type": "timestamp", "default": "now()"}),
    ("t_ident", {"name": "val", "type": "string", "identity": True}),
]


def _doc(mfl, project_dir, entity_name, column):
    rel_path = "models/" + entity_name + ".yml"
    ref = mfl.ModelFileRef(
        package="shop",
        path=str(Path(project_dir) / rel_path),
        rel_path=rel_path,
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "entities": [
            {
                "name": entity_name,
                "columns": [
                    {"name": "id", "type": "integer", "primary_key": True},
                    dict(column),
                ],
            }
        ],
    }
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 2,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 4,
        "/entities/0/columns/0": 5,
        "/entities/0/columns/0/name": 5,
        "/entities/0/columns/0/type": 6,
        "/entities/0/columns/0/primary_key": 7,
        "/entities/0/columns/1": 8,
        "/entities/0/columns/1/name": 8,
    }
    line = 9
    for key in column:
        if key == "name":
            continue
        positions["/entities/0/columns/1/" + key] = line
        line += 1
    return mfl.RawDocument(ref=ref, data=data, positions=positions)


def test_ac_comp_016_column_defaults_and_identity(tmp_path):
    mfl = _dep("model-file-loader")
    pc = _dep("project-config")

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )

    project = pc.ProjectConfig(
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

    docs = [_doc(mfl, str(project_dir), name, col) for name, col in CASES]

    result = model_compiler.compile_documents(docs, project, target)
    diagnostics = list(field(result, "diagnostics"))

    errors_by_path = {}
    for d in diagnostics:
        if field(d, "severity") == "error":
            errors_by_path.setdefault(field(d, "path"), []).append(field(d, "code"))

    # The first five defaults are accepted: no errors in their files.
    for name in ("t_zero", "t_neg", "t_str", "t_ts", "t_bool"):
        rel = "models/" + name + ".yml"
        assert rel not in errors_by_path, (rel, errors_by_path.get(rel), [str(d) for d in diagnostics])

    # "now()" gives E215.
    now_codes = errors_by_path.get("models/t_now.yml", [])
    assert "E215" in now_codes, [str(d) for d in diagnostics]
    assert "E213" not in now_codes

    # The identity string column gives E213.
    ident_codes = errors_by_path.get("models/t_ident.yml", [])
    assert "E213" in ident_codes, [str(d) for d in diagnostics]
    assert "E215" not in ident_codes

    # E215 / E213 appear nowhere else.
    for path, codes in errors_by_path.items():
        if path != "models/t_now.yml":
            assert "E215" not in codes, (path, codes)
        if path != "models/t_ident.yml":
            assert "E213" not in codes, (path, codes)

    assert field(result, "ok") is False
    assert field(result, "manifest") is None