import dataclasses
import os

import model_compiler


# ---------------------------------------------------------------------------
# Local stand-ins for the documented dependency data types, field-for-field
# and in the documented order.
# ---------------------------------------------------------------------------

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
    data: object
    positions: dict


@dataclasses.dataclass
class ProjectConfig:
    name: str = "shop"
    version: str = "0.1.0"
    project_dir: str = "/"
    profile: str = "shop"
    model_paths: list = dataclasses.field(default_factory=lambda: ["models"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = dataclasses.field(default_factory=dict)
    cli_vars: dict = dataclasses.field(default_factory=dict)
    defaults: dict = dataclasses.field(default_factory=lambda: {
        "schema": "main", "enforcement": "auto",
        "strict_constraints": False, "audit_schema": "main"})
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _escape(seg):
    return str(seg).replace("~", "~0").replace("/", "~1")


def _positions(data):
    positions = {}
    counter = [0]

    def walk(value, pointer):
        counter[0] += 1
        positions[pointer] = counter[0]
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _doc(tmp_path, entities, fname="m.yml"):
    data = {"version": 1, "entities": entities}
    ref = ModelFileRef(
        package="shop",
        path=os.path.join(str(tmp_path), "models", fname),
        rel_path="models/" + fname,
        model_path="models",
        rel_dir="",
    )
    return RawDocument(ref=ref, data=data, positions=_positions(data))


def _compile(tmp_path, entities):
    project = ProjectConfig(project_dir=str(tmp_path))
    target = TargetConfig()
    doc = _doc(tmp_path, entities)
    return model_compiler.compile_documents(
        [doc], project, target, repo_root=str(tmp_path))


def _codes(result):
    return [field(d, "code") for d in field(result, "diagnostics")]


def _column(node, name):
    for c in field(node, "columns"):
        if field(c, "name") == name:
            return c
    raise AssertionError("column %s not found" % name)


def test_ac_comp_007_primary_key_forms(tmp_path):
    os.makedirs(os.path.join(str(tmp_path), "models"), exist_ok=True)

    # --- a and b: valid primary keys ---
    entities_ok = [
        {"name": "a", "columns": [
            {"name": "id", "type": "bigint", "primary_key": True},
            {"name": "label", "type": "string"},
        ]},
        {"name": "b", "columns": [
            {"name": "x", "type": "integer"},
            {"name": "y", "type": "integer"},
            {"name": "note", "type": "string"},
        ], "primary_key": {"columns": ["x", "y"], "name": "pk_bee"}},
    ]
    result = _compile(tmp_path, entities_ok)
    assert field(result, "ok") is True, _codes(result)
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")

    node_a = nodes["entity.shop.a"]
    pk_a = field(node_a, "primary_key")
    assert pk_a is not None
    assert field(pk_a, "name") == "pk_a"
    assert list(field(pk_a, "columns")) == ["id"]
    assert field(_column(node_a, "id"), "nullable") is False

    node_b = nodes["entity.shop.b"]
    pk_b = field(node_b, "primary_key")
    assert pk_b is not None
    assert field(pk_b, "name") == "pk_bee"
    assert list(field(pk_b, "columns")) == ["x", "y"]

    # --- c: both forms -> E214 ---
    entities_c = [
        {"name": "c", "columns": [
            {"name": "id", "type": "bigint", "primary_key": True},
            {"name": "label", "type": "string"},
        ], "primary_key": ["id"]},
    ]
    result_c = _compile(tmp_path, entities_c)
    assert field(result_c, "ok") is False
    assert field(result_c, "manifest") is None
    assert "E214" in _codes(result_c), _codes(result_c)

    # --- d: key column explicitly nullable true -> E212 ---
    entities_d = [
        {"name": "d", "columns": [
            {"name": "k", "type": "bigint", "nullable": True},
            {"name": "label", "type": "string"},
        ], "primary_key": ["k"]},
    ]
    result_d = _compile(tmp_path, entities_d)
    assert field(result_d, "ok") is False
    assert field(result_d, "manifest") is None
    assert "E212" in _codes(result_d), _codes(result_d)