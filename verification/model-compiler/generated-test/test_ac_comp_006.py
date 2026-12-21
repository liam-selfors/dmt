# hotdocs-criterion: sha256:9d5645a1285c4e7ec6251f6f165834ad1436aba1979acc0a1cfdd37cad23e547
"""AC-COMP-006: column types are parsed and stored canonically; a bad type is E205.

Given an entity with columns typed "VARCHAR(20)", "number(10,2)" and "integr"
When compile_documents runs
Then the first two are stored as "string(20)" and "decimal(10,2)" and the
third gives E205 at its type line.

A compile with an error diagnostic has no manifest, so the stored types are
checked on a second compile holding only the two valid columns.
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


def load_dep(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


VALID_COLUMNS = (
    "      - name: code\n"
    '        type: "VARCHAR(20)"\n'
    "      - name: amount\n"
    '        type: "number(10,2)"\n'
)

BAD_COLUMN = (
    "      - name: qty\n"
    "        type: integr\n"
)

HEADER = (
    "version: 1\n"
    "entities:\n"
    "  - name: items\n"
    "    columns:\n"
)

# 1 version, 2 entities, 3 name, 4 columns, 5 name, 6 type, 7 name, 8 type,
# 9 name, 10 type: integr
BAD_TYPE_LINE = 10
BAD_TYPE_POINTER = "/entities/0/columns/2/type"


def make_project(root, model_text):
    project_dir = root / "proj"
    (project_dir / "models").mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
        encoding="utf-8",
    )
    (project_dir / "models" / "items.yml").write_text(model_text, encoding="utf-8")
    return project_dir


def build_inputs(project_dir):
    project_config = load_dep("project-config")
    loader = load_dep("model-file-loader")
    project = project_config.load_project(str(project_dir))
    target_cls = getattr(project_config, "TargetConfig", None)
    if target_cls is not None:
        target = target_cls(
            profile_name="shop",
            target_name="dev",
            type="duckdb",
            schema="main",
            database=None,
            threads=4,
            credentials={"path": "dev.duckdb"},
        )
    else:
        target = project_config.load_target(
            project, profiles_dir=str(project_dir), target="dev"
        )
    docs = loader.load_all(project, target=target)
    return loader, project, target, docs


def test_bad_type_gives_e205_at_type_line(tmp_path):
    project_dir = make_project(tmp_path, HEADER + VALID_COLUMNS + BAD_COLUMN)
    loader, project, target, docs = build_inputs(project_dir)
    assert len(docs) == 1
    assert loader.line_of(docs[0], BAD_TYPE_POINTER) == BAD_TYPE_LINE

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = list(field(result, "diagnostics"))
    e205 = [d for d in diagnostics if field(d, "code") == "E205"]
    assert len(e205) == 1, [str(d) for d in diagnostics]
    diag = e205[0]
    assert field(diag, "severity") == "error"
    assert field(diag, "line") == BAD_TYPE_LINE
    assert field(diag, "path") == "models/items.yml"
    assert "integr" in field(diag, "message")

    assert result.ok is False
    assert field(result, "manifest") is None


def test_valid_types_stored_in_canonical_form(tmp_path):
    project_dir = make_project(tmp_path, HEADER + VALID_COLUMNS)
    loader, project, target, docs = build_inputs(project_dir)
    assert len(docs) == 1

    result = model_compiler.compile_documents(docs, project, target)

    diagnostics = list(field(result, "diagnostics"))
    assert [d for d in diagnostics if field(d, "code") == "E205"] == []
    assert result.ok is True, [str(d) for d in diagnostics]
    manifest = field(result, "manifest")
    assert manifest is not None

    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.items"]
    types = {field(c, "name"): field(c, "type") for c in field(node, "columns")}
    assert types["code"] == "string(20)"
    assert types["amount"] == "decimal(10,2)"