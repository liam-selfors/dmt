# hotdocs-criterion: sha256:6170937713a03ab03e83fa05ad088acd46703458d2c3cb5c47a61993d636adbb
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import model_compiler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# Local stand-ins with the documented fields, in the documented order.

@dataclasses.dataclass
class ProjectConfig:
    name: str = None
    version: str = "0.1.0"
    project_dir: str = None
    profile: str = None
    model_paths: list = dataclasses.field(default_factory=lambda: ["models"])
    fixture_paths: list = dataclasses.field(default_factory=lambda: ["fixtures"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = dataclasses.field(default_factory=dict)
    cli_vars: dict = dataclasses.field(default_factory=dict)
    defaults: dict = dataclasses.field(default_factory=dict)
    models: dict = dataclasses.field(default_factory=dict)
    lint: dict = dataclasses.field(default_factory=dict)
    quoting: dict = dataclasses.field(default_factory=lambda: {"identifier": False})
    on_apply_start: list = dataclasses.field(default_factory=list)
    on_apply_end: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class TargetConfig:
    profile_name: str = None
    target_name: str = None
    type: str = None
    schema: str = None
    database: str = None
    threads: int = 4
    credentials: dict = dataclasses.field(default_factory=dict)


@dataclasses.dataclass(frozen=True)
class ModelFileRef:
    package: str = None
    path: str = None
    rel_path: str = None
    model_path: str = None
    rel_dir: str = None


@dataclasses.dataclass
class RawDocument:
    ref: object = None
    data: object = None
    positions: dict = dataclasses.field(default_factory=dict)


def _find_gen():
    try:
        for p in Path(model_compiler.__file__).resolve().parents:
            if p.name == "gen" and p.is_dir():
                return p
    except Exception:
        pass
    cand = Path.cwd() / "gen"
    if cand.is_dir():
        return cand
    return None


def _dep(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if not path.is_file():
        return None
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _classes():
    classes = {
        "ProjectConfig": ProjectConfig,
        "TargetConfig": TargetConfig,
        "ModelFileRef": ModelFileRef,
        "RawDocument": RawDocument,
    }
    gen = _find_gen()
    if gen is None:
        return classes
    try:
        pc = _dep(gen, "project-config")
        mfl = _dep(gen, "model-file-loader")
    except Exception:
        return classes
    if pc is not None:
        for n in ("ProjectConfig", "TargetConfig"):
            if hasattr(pc, n):
                classes[n] = getattr(pc, n)
    if mfl is not None:
        for n in ("ModelFileRef", "RawDocument"):
            if hasattr(mfl, n):
                classes[n] = getattr(mfl, n)
    return classes


def _positions(data):
    positions = {}
    counter = [1]

    def esc(seg):
        return str(seg).replace("~", "~0").replace("/", "~1")

    def walk(value, pointer):
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for k, v in value.items():
                counter[0] += 1
                walk(v, pointer + "/" + esc(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                counter[0] += 1
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


TEMPLATE = {
    "name": "audit",
    "columns": [
        {"name": "created_at", "type": "timestamp"},
        {"name": "updated_at", "type": "timestamp"},
    ],
}

FIRST_ENTITY = {
    "name": "orders",
    "templates": ["audit"],
    "columns": [{"name": "id", "type": "bigint"}],
}

SECOND_ENTITY = {
    "name": "events",
    "templates": ["audit"],
    "columns": [{"name": "created_at", "type": "timestamp"}],
}

MODEL_YAML_HEAD = (
    "version: 1\n"
    "templates:\n"
    "  - name: audit\n"
    "    columns:\n"
    "      - name: created_at\n"
    "        type: timestamp\n"
    "      - name: updated_at\n"
    "        type: timestamp\n"
    "entities:\n"
    "  - name: orders\n"
    "    templates: [audit]\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
)

MODEL_YAML_SECOND = (
    "  - name: events\n"
    "    templates: [audit]\n"
    "    columns:\n"
    "      - name: created_at\n"
    "        type: timestamp\n"
)


def _compile(tmp_path, entities):
    cls = _classes()
    proj_dir = tmp_path / "proj"
    (proj_dir / "models").mkdir(parents=True)
    (proj_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    text = MODEL_YAML_HEAD + (MODEL_YAML_SECOND if len(entities) > 1 else "")
    model_file = proj_dir / "models" / "m.yml"
    model_file.write_text(text)

    project = cls["ProjectConfig"](
        name="shop",
        version="0.1.0",
        project_dir=str(proj_dir.resolve()),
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
    target = cls["TargetConfig"](
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )
    ref = cls["ModelFileRef"](
        package="shop",
        path=str(model_file.resolve()),
        rel_path="models/m.yml",
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "templates": [TEMPLATE],
        "entities": list(entities),
    }
    doc = cls["RawDocument"](ref=ref, data=data, positions=_positions(data))
    return model_compiler.compile_documents([doc], project, target)


def test_template_columns_appended_in_order(tmp_path):
    result = _compile(tmp_path, [FIRST_ENTITY])
    diags = field(result, "diagnostics")
    assert field(result, "ok") is True, [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.orders"]
    names = [field(c, "name") for c in field(node, "columns")]
    assert names == ["id", "created_at", "updated_at"]


def test_template_column_colliding_with_own_column_is_e218(tmp_path):
    result = _compile(tmp_path, [FIRST_ENTITY, SECOND_ENTITY])
    diags = field(result, "diagnostics")
    e218 = [d for d in diags if field(d, "code") == "E218"]
    assert e218, [str(d) for d in diags]
    for d in e218:
        assert field(d, "severity") == "error"
    nodes_hit = {field(d, "node") for d in e218}
    assert "entity.shop.events" in nodes_hit, [str(d) for d in e218]
    assert "entity.shop.orders" not in nodes_hit, [str(d) for d in e218]
    assert field(result, "ok") is False
    assert field(result, "manifest") is None