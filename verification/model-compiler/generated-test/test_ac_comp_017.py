import dataclasses
import os

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(frozen=True)
class ModelFileRef:
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclasses.dataclass
class RawDocument:
    ref: ModelFileRef
    data: dict
    positions: dict


@dataclasses.dataclass
class ProjectConfig:
    name: str = "shop"
    version: str = "0.1.0"
    project_dir: str = "/tmp/shop"
    profile: str = "shop"
    model_paths: list = dataclasses.field(default_factory=lambda: ["models"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = dataclasses.field(default_factory=dict)
    cli_vars: dict = dataclasses.field(default_factory=dict)
    defaults: dict = dataclasses.field(
        default_factory=lambda: {
            "schema": None,
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": None,
        }
    )
    models: dict = dataclasses.field(default_factory=dict)
    lint: dict = dataclasses.field(default_factory=dict)
    quoting: dict = dataclasses.field(default_factory=lambda: {"identifier": False})
    on_apply_start: list = dataclasses.field(default_factory=list)
    on_apply_end: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class TargetConfig:
    profile_name: str = "shop"
    target_name: str = "dev"
    type: str = "duckdb"
    schema: str = "main"
    database: object = None
    threads: int = 4
    credentials: dict = dataclasses.field(default_factory=lambda: {"path": "dev.duckdb"})


def _escape(seg):
    return str(seg).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [1]

    def walk(value, pointer):
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for k, v in value.items():
                counter[0] += 1
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                counter[0] += 1
                walk(v, pointer + "/" + _escape(i))

    walk(data, "")
    return positions


def _entity(name, schema):
    return {
        "name": name,
        "schema": schema,
        "columns": [
            {"name": "id", "type": "bigint"},
            {"name": "label", "type": "string"},
        ],
        "primary_key": ["id"],
        "indexes": [{"name": "ix_shared", "columns": ["label"]}],
    }


def _doc(tmp_path, entities):
    project_dir = str(tmp_path / "shop")
    data = {"version": 1, "entities": entities}
    ref = ModelFileRef(
        package="shop",
        path=os.path.join(project_dir, "models", "entities.yml"),
        rel_path="models/entities.yml",
        model_path="models",
        rel_dir="",
    )
    return RawDocument(ref=ref, data=data, positions=_positions(data)), project_dir


def _run(tmp_path, entities):
    doc, project_dir = _doc(tmp_path, entities)
    project = ProjectConfig(project_dir=project_dir)
    target = TargetConfig()
    result = model_compiler.compile_documents([doc], project, target)
    diags = list(field(result, "diagnostics"))
    return result, [d for d in diags if field(d, "code") == "E217"]


def test_index_name_shared_in_same_schema_gives_one_e217_not_across_schemas(tmp_path):
    entities = [
        _entity("alpha", "core"),
        _entity("beta", "core"),
        _entity("gamma", "sales"),
        _entity("delta", "finance"),
    ]
    _, e217 = _run(tmp_path, entities)
    assert len(e217) == 1, [str(d) for d in e217]
    node = field(e217[0], "node")
    if node is not None:
        assert node in ("entity.shop.alpha", "entity.shop.beta")
        assert node not in ("entity.shop.gamma", "entity.shop.delta")


def test_index_name_shared_across_different_schemas_gives_no_e217(tmp_path):
    entities = [
        _entity("gamma", "sales"),
        _entity("delta", "finance"),
    ]
    _, e217 = _run(tmp_path, entities)
    assert e217 == [], [str(d) for d in e217]


def test_same_schema_pair_alone_gives_exactly_one_e217(tmp_path):
    entities = [
        _entity("alpha", "core"),
        _entity("beta", "core"),
    ]
    result, e217 = _run(tmp_path, entities)
    assert len(e217) == 1, [str(d) for d in e217]
    assert field(e217[0], "severity") == "error"
    assert field(result, "ok") is False
    assert field(result, "manifest") is None