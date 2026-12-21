# hotdocs-criterion: sha256:66cc2ebfe4aa16a41655982fe4d6b919b0577eed8da60cadfa39a7af8b9c1e28
"""AC-COMP-005: template columns are appended after the entity's own, in
list order; a template column clashing with an own column is E218."""

import dataclasses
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


def _gen_dir():
    return next(
        p for p in Path(model_compiler.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    path = flat if flat.is_file() else pkg
    if not path.is_file():
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


# Fallback shapes, used only if a dependency's module cannot be located.
@dataclasses.dataclass(frozen=True)
class _ModelFileRef:
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclasses.dataclass
class _RawDocument:
    ref: object
    data: object
    positions: dict


@dataclasses.dataclass
class _ProjectConfig:
    name: str
    version: str
    project_dir: str
    profile: str
    model_paths: list
    fixture_paths: list
    target_path: str
    packages_install_path: str
    vars: dict
    cli_vars: dict
    defaults: dict
    models: dict
    lint: dict
    quoting: dict
    on_apply_start: list
    on_apply_end: list


@dataclasses.dataclass
class _TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def _classes():
    loader = _dependency("model-file-loader")
    config = _dependency("project-config")
    ref_cls = getattr(loader, "ModelFileRef", None) if loader else None
    doc_cls = getattr(loader, "RawDocument", None) if loader else None
    proj_cls = getattr(config, "ProjectConfig", None) if config else None
    tgt_cls = getattr(config, "TargetConfig", None) if config else None
    return (
        ref_cls or _ModelFileRef,
        doc_cls or _RawDocument,
        proj_cls or _ProjectConfig,
        tgt_cls or _TargetConfig,
    )


def _escape(segment):
    return str(segment).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [1]

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for key, child in value.items():
                walk(child, pointer + "/" + _escape(key))
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, pointer + "/" + str(index))

    walk(data, "")
    return positions


def _project_and_target(tmp_path):
    _, _, proj_cls, tgt_cls = _classes()
    project = proj_cls(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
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
    target = tgt_cls(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    return project, target


def _document(tmp_path, entities):
    ref_cls, doc_cls, _, _ = _classes()
    data = {
        "version": 1,
        "templates": [
            {
                "name": "audit",
                "columns": [
                    {"name": "created_at", "type": "timestamp"},
                    {"name": "updated_at", "type": "timestamp"},
                ],
            }
        ],
        "entities": entities,
    }
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    ref = ref_cls(
        package="shop",
        path=str(models_dir / "model.yml"),
        rel_path="models/model.yml",
        model_path="models",
        rel_dir="",
    )
    return doc_cls(ref=ref, data=data, positions=_positions(data))


FIRST = {
    "name": "first_entity",
    "templates": ["audit"],
    "columns": [{"name": "id", "type": "bigint"}],
}

SECOND = {
    "name": "second_entity",
    "templates": ["audit"],
    "columns": [{"name": "created_at", "type": "timestamp"}],
}


def test_second_entity_clashing_with_template_column_gets_e218(tmp_path):
    project, target = _project_and_target(tmp_path)
    doc = _document(tmp_path, [dict(FIRST), dict(SECOND)])

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = list(field(result, "diagnostics"))
    e218 = [d for d in diagnostics if field(d, "code") == "E218"]
    assert e218, "expected an E218 diagnostic, got: " + repr([str(d) for d in diagnostics])
    for d in e218:
        assert field(d, "severity") == "error"
        node = field(d, "node")
        assert node is None or node == "entity.shop.second_entity", node
        assert node != "entity.shop.first_entity"

    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_first_entity_columns_are_own_then_template_in_order(tmp_path):
    project, target = _project_and_target(tmp_path)
    doc = _document(tmp_path, [dict(FIRST)])

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = list(field(result, "diagnostics"))
    assert field(result, "ok") is True, repr([str(d) for d in diagnostics])
    assert not [d for d in diagnostics if field(d, "code") == "E218"]

    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes.get("entity.shop.first_entity")
    if node is None:
        matches = [n for n in nodes.values() if field(n, "name") == "first_entity"]
        assert len(matches) == 1, list(nodes)
        node = matches[0]

    names = [field(c, "name") for c in field(node, "columns")]
    assert names == ["id", "created_at", "updated_at"]