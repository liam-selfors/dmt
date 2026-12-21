# hotdocs-criterion: sha256:72e43992b3d8729f294111226ae5e5409b4d9098659ea714309bc3f55ff8f149
"""AC-COMP-001: schema issues become E102 at the offending value's line;
a document with an E102 contributes nothing further, other documents still compile.
"""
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
    """Load a dependency from the tool's own gen/ copy, sharing one module copy."""
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


BAD_LINES = [
    "version: 1",
    "entities:",
    "  - name: orders",
    "    columns:",
    "      - name: order_id",
    "        type: bigint",
    "      - name: note",
    "        type: string",
    '        nullable: "yes"',
]
NULLABLE_LINE = 9
NULLABLE_POINTER = "/entities/0/columns/1/nullable"

GOOD_LINES = [
    "version: 1",
    "entities:",
    "  - name: customer",
    "    columns:",
    "      - name: customer_id",
    "        type: bigint",
    "        primary_key: true",
]

BAD_REL = "models/bad.yml"
GOOD_REL = "models/customer.yml"


def _build_inputs(tmp_path):
    project_config = _dependency("project-config")
    model_file_loader = _dependency("model-file-loader")

    project_dir = tmp_path / "proj"
    models = project_dir / "models"
    models.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (models / "bad.yml").write_text("\n".join(BAD_LINES) + "\n", encoding="utf-8")
    (models / "customer.yml").write_text(
        "\n".join(GOOD_LINES) + "\n", encoding="utf-8"
    )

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
    # schema / audit_schema are filled from the target by callers.
    defaults = field(project, "defaults")
    if defaults.get("schema") is None:
        defaults["schema"] = "main"
    if defaults.get("audit_schema") is None:
        defaults["audit_schema"] = "main"

    docs = model_file_loader.load_all(project, target=target)
    return model_file_loader, project, target, docs


def test_ac_comp_001_schema_issue_is_e102_and_other_documents_still_compile(tmp_path):
    model_file_loader, project, target, docs = _build_inputs(tmp_path)

    # Preconditions: the two documents of the Given clause.
    by_rel = {field(field(d, "ref"), "rel_path"): d for d in docs}
    assert set(by_rel) == {BAD_REL, GOOD_REL}
    bad_doc = by_rel[BAD_REL]
    good_doc = by_rel[GOOD_REL]
    assert field(bad_doc, "data")["entities"][0]["columns"][1]["nullable"] == "yes"
    assert field(good_doc, "data")["entities"][0]["name"] == "customer"
    assert model_file_loader.line_of(bad_doc, NULLABLE_POINTER) == NULLABLE_LINE

    result = model_compiler.compile_documents(list(docs), project, target)

    # Then: the result is not ok
    assert field(result, "ok") is False

    diagnostics = list(field(result, "diagnostics"))

    # ... has one E102 diagnostic whose line is the nullable value line
    e102 = [d for d in diagnostics if field(d, "code") == "E102"]
    assert len(e102) == 1, [str(d) for d in diagnostics]
    diag = e102[0]
    assert field(diag, "severity") == "error"
    assert field(diag, "line") == NULLABLE_LINE
    assert field(diag, "path") == BAD_REL

    # ... and no diagnostic for the valid document
    for d in diagnostics:
        assert field(d, "path") != GOOD_REL, str(d)
        assert field(d, "node") != "entity.shop.customer", str(d)