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


@dataclasses.dataclass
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


def test_ac_comp_008_default_constraint_names(tmp_path):
    project_dir = str(tmp_path / "proj")
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)

    data = {
        "version": 1,
        "entities": [
            {
                "name": "orders",
                "columns": [
                    {"name": "a", "type": "integer"},
                    {"name": "b", "type": "integer"},
                    {"name": "c", "type": "integer"},
                    {"name": "code", "type": "string", "unique": True},
                ],
                "unique_keys": [{"columns": ["a", "b"]}],
                "indexes": [{"columns": ["c"]}],
                "checks": [
                    {"expression": "a > 0"},
                    {"name": "ck_named", "expression": "b > 0"},
                    {"expression": "c > 0"},
                ],
            }
        ],
    }

    ref = ModelFileRef(
        package="shop",
        path=os.path.join(project_dir, "models", "orders.yml"),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    doc = RawDocument(ref=ref, data=data, positions=_positions(data))

    project = ProjectConfig(
        name="shop",
        version="0.1.0",
        project_dir=project_dir,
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
    target = TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )

    result = model_compiler.compile_documents([doc], project, target)

    diagnostics = field(result, "diagnostics")
    manifest = field(result, "manifest")
    assert manifest is not None, [str(d) for d in diagnostics]

    nodes = field(manifest, "nodes")
    node = nodes.get("entity.shop.orders")
    if node is None:
        matches = [n for n in nodes.values() if field(n, "name") == "orders"]
        assert len(matches) == 1, list(nodes)
        node = matches[0]

    uq_names = [field(k, "name") for k in field(node, "unique_keys")]
    uq_cols = [list(field(k, "columns")) for k in field(node, "unique_keys")]
    assert uq_names == ["uq_orders_a_b", "uq_orders_code"]
    assert uq_cols == [["a", "b"], ["code"]]

    ix_names = [field(i, "name") for i in field(node, "indexes")]
    assert ix_names == ["ix_orders_c"]

    ck_names = [field(c, "name") for c in field(node, "checks")]
    ck_exprs = [field(c, "expression") for c in field(node, "checks")]
    assert ck_names == ["ck_orders_1", "ck_named", "ck_orders_2"]
    assert ck_exprs == ["a > 0", "b > 0", "c > 0"]