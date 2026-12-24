# hotdocs-criterion: sha256:95c11e6c0f8de581f5f4ea65063b0890913a845217fa590782b010a75d3cc25a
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
    resolved = str(path.resolve())
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if str(Path(existing.__file__).resolve()) == resolved:
            return existing
    return load_module(str(path), module_name)


A_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    schema: core\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "    primary_key: [customer_id]\n"
)

B_YML = (
    "version: 1\n"
    "# second file\n"
    "# declares the same entity in another case\n"
    "entities:\n"
    "  - name: Customer\n"
    "    schema: core\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "    primary_key: [customer_id]\n"
)


def test_ac_comp_030_duplicate_entity_case_insensitive(tmp_path):
    project_config = _load_dep("project-config")
    model_file_loader = _load_dep("model-file-loader")

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (models_dir / "a.yml").write_text(A_YML)
    (models_dir / "b.yml").write_text(B_YML)

    project = project_config.load_project(str(project_dir))
    target = project_config.TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="core",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )

    docs = []
    for name in ("a.yml", "b.yml"):
        ref = model_file_loader.ModelFileRef(
            package="shop",
            path=str((models_dir / name).resolve()),
            rel_path="models/" + name,
            model_path="models",
            rel_dir="",
        )
        docs.append(model_file_loader.load_file(ref, project, target=target))

    # Sanity: the declarations are where the criterion says.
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