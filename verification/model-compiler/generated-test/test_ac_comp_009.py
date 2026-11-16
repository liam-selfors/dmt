import dataclasses
import os

import pytest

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
    project_dir: str = "/"
    profile: str = "shop"
    model_paths: list = dataclasses.field(default_factory=lambda: ["models"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = dataclasses.field(default_factory=dict)
    cli_vars: dict = dataclasses.field(default_factory=dict)
    defaults: dict = dataclasses.field(
        default_factory=lambda: {
            "schema": "main",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "main",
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
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return positions


def _doc(tmp_path, data):
    models_dir = tmp_path / "models"
    models_dir.mkdir(parents=True, exist_ok=True)
    abs_path = str(models_dir / "shop.yml")
    with open(abs_path, "w") as fh:
        fh.write("version: 1\n")
    ref = ModelFileRef(
        package="shop",
        path=abs_path,
        rel_path="models/shop.yml",
        model_path="models",
        rel_dir="",
    )
    return RawDocument(ref=ref, data=data, positions=_positions(data))


def _project(tmp_path):
    return ProjectConfig(project_dir=os.path.abspath(str(tmp_path)))


def test_column_references_adds_fk_and_composite_pk_gives_e219(tmp_path):
    # Part 1: customer [id] and orders.customer_id references ref("customer")
    good_dir = tmp_path / "good"
    good_dir.mkdir()
    good_data = {
        "version": 1,
        "entities": [
            {
                "name": "customer",
                "columns": [{"name": "id", "type": "bigint"}],
                "primary_key": ["id"],
            },
            {
                "name": "orders",
                "columns": [
                    {"name": "order_id", "type": "bigint"},
                    {
                        "name": "customer_id",
                        "type": "bigint",
                        "references": 'ref("customer")',
                    },
                ],
                "primary_key": ["order_id"],
            },
        ],
    }
    result = model_compiler.compile_documents(
        [_doc(good_dir, good_data)], _project(good_dir), TargetConfig()
    )
    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    orders = nodes["entity.shop.orders"]
    fks = field(orders, "foreign_keys")
    matching = [fk for fk in fks if field(fk, "name") == "fk_orders_customer"]
    assert len(matching) == 1, [field(fk, "name") for fk in fks]
    fk = matching[0]
    assert list(field(fk, "columns")) == ["customer_id"]
    assert field(fk, "ref_unique_id") == "entity.shop.customer"
    assert list(field(fk, "referenced_columns")) == ["id"]

    # Part 2: line_item.x references ref("pair") where pair has PK [a, b]
    bad_dir = tmp_path / "bad"
    bad_dir.mkdir()
    bad_data = {
        "version": 1,
        "entities": [
            {
                "name": "pair",
                "columns": [
                    {"name": "a", "type": "integer"},
                    {"name": "b", "type": "integer"},
                ],
                "primary_key": ["a", "b"],
            },
            {
                "name": "line_item",
                "columns": [
                    {"name": "id", "type": "integer"},
                    {"name": "x", "type": "integer", "references": 'ref("pair")'},
                ],
                "primary_key": ["id"],
            },
        ],
    }
    result2 = model_compiler.compile_documents(
        [_doc(bad_dir, bad_data)], _project(bad_dir), TargetConfig()
    )
    diags2 = field(result2, "diagnostics")
    e219 = [
        d
        for d in diags2
        if field(d, "code") == "E219" and field(d, "severity") == "error"
    ]
    assert e219, [str(d) for d in diags2]
    assert any(field(d, "node") == "entity.shop.line_item" for d in e219), [
        str(d) for d in e219
    ]
    assert field(result2, "ok") is False
    assert field(result2, "manifest") is None