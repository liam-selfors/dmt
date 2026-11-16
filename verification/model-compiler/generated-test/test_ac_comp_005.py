import dataclasses
from dataclasses import dataclass, field as dc_field

import pytest

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(frozen=True)
class ModelFileRef:
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclass
class RawDocument:
    ref: ModelFileRef
    data: dict
    positions: dict


@dataclass
class ProjectConfig:
    name: str
    version: str
    project_dir: str
    profile: str
    model_paths: list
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


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


def _escape(seg):
    return str(seg).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [1]

    def walk(value, pointer):
        positions[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _doc(tmp_path, rel_name, data):
    ref = ModelFileRef(
        package="shop",
        path=str(tmp_path / "models" / rel_name),
        rel_path="models/" + rel_name,
        model_path="models",
        rel_dir="",
    )
    return RawDocument(ref=ref, data=data, positions=_positions(data))


def _project(tmp_path):
    return ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=str(tmp_path),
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


def _target(tmp_path):
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": str(tmp_path / "dev.duckdb")},
    )


TEMPLATE = {
    "name": "audit",
    "columns": [
        {"name": "created_at", "type": "timestamp"},
        {"name": "updated_at", "type": "timestamp"},
    ],
}

FIRST = {
    "name": "events",
    "templates": ["audit"],
    "columns": [{"name": "id", "type": "bigint"}],
}

SECOND = {
    "name": "logs",
    "templates": ["audit"],
    "columns": [{"name": "created_at", "type": "timestamp"}],
}


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def test_template_columns_appended_and_collision_is_e218(tmp_path):
    project = _project(tmp_path)
    target = _target(tmp_path)

    # First entity alone: compiles and columns are own then template, in order.
    docs_ok = [
        _doc(
            tmp_path,
            "events.yml",
            {"version": 1, "templates": [TEMPLATE], "entities": [FIRST]},
        )
    ]
    result_ok = model_compiler.compile_documents(docs_ok, project, target)
    errors = [
        d for d in field(result_ok, "diagnostics") if field(d, "severity") == "error"
    ]
    assert errors == [], [str(d) for d in errors]
    assert field(result_ok, "ok") is True
    manifest = field(result_ok, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.events"]
    col_names = [field(c, "name") for c in field(node, "columns")]
    assert col_names == ["id", "created_at", "updated_at"]

    # Both entities: the second gets E218, the first does not.
    docs_both = [
        _doc(
            tmp_path,
            "events.yml",
            {"version": 1, "templates": [TEMPLATE], "entities": [FIRST, SECOND]},
        )
    ]
    result = model_compiler.compile_documents(docs_both, project, target)
    diags = field(result, "diagnostics")
    e218 = [d for d in diags if field(d, "code") == "E218"]
    assert e218, "expected E218, got %r" % _codes(result)
    for d in e218:
        assert field(d, "severity") == "error"
        node_id = field(d, "node")
        assert node_id != "entity.shop.events"
    assert any(
        field(d, "node") in ("entity.shop.logs", None) for d in e218
    )
    assert field(result, "ok") is False
    assert field(result, "manifest") is None