# hotdocs-criterion: sha256:d93ddd85496beb2c2e87ca36dae34fdb29090e7193b9116a6b6b5ef4adb8f31e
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


def _dep_path(slug):
    gen = next(p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen")
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def load_dep(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


A_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    schema: core\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
)

B_YML = (
    "version: 1\n"
    "# second file\n"
    "# declares the same entity in another case\n"
    "entities:\n"
    "  - name: Customer\n"
    "    schema: core\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
)


def test_ac_comp_030_duplicate_entity_case_insensitive(tmp_path):
    project_config = load_dep("project-config")
    model_file_loader = load_dep("model-file-loader")

    project_dir = tmp_path / "shop"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project_dir / "models" / "a.yml").write_text(A_YML)
    (project_dir / "models" / "b.yml").write_text(B_YML)

    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "main"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "main"

    docs = model_file_loader.load_all(project, target=target)
    docs = sorted(docs, key=lambda d: field(field(d, "ref"), "rel_path"))
    rel_paths = [field(field(d, "ref"), "rel_path") for d in docs]
    assert rel_paths == ["models/a.yml", "models/b.yml"]

    # Sanity: the declarations are on the lines the criterion names.
    assert model_file_loader.line_of(docs[0], "/entities/0/name") == 3
    assert model_file_loader.line_of(docs[1], "/entities/0/name") == 5

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = list(field(result, "diagnostics"))
    e201 = [d for d in diagnostics if field(d, "code") == "E201"]
    assert len(e201) == 1, [str(d) for d in diagnostics]
    diag = e201[0]
    assert field(diag, "path") == "models/b.yml"
    assert field(diag, "line") == 5
    assert field(diag, "message") == (
        "duplicate entity entity.shop.Customer, first declared in models/a.yml:3"
    )
    assert field(diag, "severity") == "error"
    assert field(result, "ok") is False
    assert field(result, "manifest") is None