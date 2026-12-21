# hotdocs-criterion: sha256:76a34ed6d80ba0123878b6183c62c75d9653aef710b0371af92403c87152b62c
"""AC-COMP-005: template columns are appended after an entity's own columns,
and a template column colliding with an existing column is E218.

`manifest` is null whenever any error diagnostic exists, so the Then clause is
checked in two compiles: the first entity alone (column order, read from the
manifest) and both entities together (E218 on the second, none on the first).
"""
import importlib.util
import os
import sys
from pathlib import Path

import model_compiler


FIRST_UID = "entity.shop.customer"
SECOND_UID = "entity.shop.orders"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dependency(slug):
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
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


TEMPLATE_YAML = (
    "templates:\n"
    "  - name: audit\n"
    "    columns:\n"
    "      - name: created_at\n"
    "        type: timestamp\n"
    "      - name: updated_at\n"
    "        type: timestamp\n"
)

FIRST_ENTITY_YAML = (
    "  - name: customer\n"
    "    templates: [audit]\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
)

SECOND_ENTITY_YAML = (
    "  - name: orders\n"
    "    templates: [audit]\n"
    "    columns:\n"
    "      - name: created_at\n"
    "        type: timestamp\n"
)


def _compile(tmp_path, entities_yaml):
    project_config = _dependency("project-config")
    model_file_loader = _dependency("model-file-loader")

    project_dir = tmp_path / "proj"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (models_dir / "model.yml").write_text(
        "version: 1\n" + TEMPLATE_YAML + "entities:\n" + entities_yaml,
        encoding="utf-8",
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
    docs = model_file_loader.load_all(project, target=target)
    assert len(docs) == 1
    return model_compiler.compile_documents(docs, project, target)


def _diagnostics(result):
    return list(field(result, "diagnostics"))


def _errors(result):
    return [d for d in _diagnostics(result) if field(d, "severity") == "error"]


def test_template_columns_appended_after_own_columns_in_order(tmp_path):
    result = _compile(tmp_path, FIRST_ENTITY_YAML)

    assert _errors(result) == [], [str(d) for d in _errors(result)]
    assert "E218" not in [field(d, "code") for d in _diagnostics(result)]

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    assert FIRST_UID in nodes
    columns = field(nodes[FIRST_UID], "columns")
    names = [field(c, "name") for c in columns]
    assert names == ["id", "created_at", "updated_at"]
    assert field(columns[1], "type") == "timestamp"
    assert field(columns[2], "type") == "timestamp"


def test_template_column_colliding_with_own_column_is_e218(tmp_path):
    result = _compile(tmp_path, FIRST_ENTITY_YAML + SECOND_ENTITY_YAML)

    diagnostics = _diagnostics(result)
    e218 = [d for d in diagnostics if field(d, "code") == "E218"]
    assert e218, [str(d) for d in diagnostics]
    for d in e218:
        assert field(d, "severity") == "error"

    # the second entity gets E218
    assert any(field(d, "node") == SECOND_UID for d in e218), [
        str(d) for d in diagnostics
    ]

    # the first entity is unaffected: no error is attributed to it
    first_errors = [d for d in _errors(result) if field(d, "node") == FIRST_UID]
    assert first_errors == [], [str(d) for d in first_errors]

    # an error diagnostic means no manifest
    assert field(result, "manifest") is None