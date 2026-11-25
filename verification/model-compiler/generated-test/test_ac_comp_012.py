# hotdocs-criterion: sha256:be24190bfda7ef0ab991bfdca3fd9a37a5e8e978f16151d7be476cf16d6e3c9b
from dataclasses import dataclass, field as dc_field

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass
class ProjectConfig:
    name: str = "shop"
    version: str = "0.1.0"
    project_dir: str = ""
    profile: str = "shop"
    model_paths: list = dc_field(default_factory=lambda: ["models"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = dc_field(default_factory=dict)
    cli_vars: dict = dc_field(default_factory=dict)
    defaults: dict = dc_field(default_factory=dict)
    models: dict = dc_field(default_factory=dict)
    lint: dict = dc_field(default_factory=dict)
    quoting: dict = dc_field(default_factory=lambda: {"identifier": False})
    on_apply_start: list = dc_field(default_factory=list)
    on_apply_end: list = dc_field(default_factory=list)


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: object
    threads: int
    credentials: dict


@dataclass(frozen=True)
class ModelFileRef:
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclass
class RawDocument:
    ref: object
    data: object
    positions: dict


def make_project(tmp_path):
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
        defaults={"schema": "main", "enforcement": "auto",
                  "strict_constraints": False, "audit_schema": "main"},
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def make_target():
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def customer_entity():
    return {
        "name": "customer",
        "columns": [{"name": "id", "type": "bigint", "primary_key": True}],
    }


def make_doc(tmp_path, data):
    models = tmp_path / "models"
    models.mkdir(parents=True, exist_ok=True)
    fpath = models / "orders.yml"
    fpath.write_text("version: 1\n")
    ref = ModelFileRef(
        package="shop",
        path=str(fpath),
        rel_path="models/orders.yml",
        model_path="models",
        rel_dir="",
    )
    return RawDocument(ref=ref, data=data, positions={"": 1})


def fk_entity(name, col, col_type, references, ref_cols):
    return {
        "name": name,
        "columns": [
            {"name": "oid", "type": "bigint", "primary_key": True},
            {"name": col, "type": col_type},
        ],
        "foreign_keys": [
            {"columns": [col], "references": references,
             "referenced_columns": ref_cols},
        ],
    }


SOURCES = [{
    "name": "ext",
    "schema": "ext",
    "tables": [{"name": "regions", "columns": []}],
}]


def compile_entities(tmp_path, entities, sources=None):
    data = {"version": 1, "entities": [customer_entity()] + entities}
    if sources is not None:
        data["sources"] = sources
    doc = make_doc(tmp_path, data)
    return model_compiler.compile_documents([doc], make_project(tmp_path), make_target())


def errors(result):
    return [d for d in field(result, "diagnostics") if field(d, "severity") == "error"]


def e210s(result):
    return [d for d in field(result, "diagnostics") if field(d, "code") == "E210"]


def test_integer_fk_to_bigint_accepted(tmp_path):
    result = compile_entities(
        tmp_path,
        [fk_entity("orders_int", "cust_int_id", "integer", "ref('customer')", ["id"])],
    )
    assert e210s(result) == []
    assert errors(result) == [], [str(d) for d in errors(result)]
    assert field(result, "ok") is True
    assert field(result, "manifest") is not None


def test_string_fk_to_bigint_gives_e210(tmp_path):
    result = compile_entities(
        tmp_path,
        [fk_entity("orders_str", "cust_str_id", "string", "ref('customer')", ["id"])],
    )
    diags = e210s(result)
    assert len(diags) == 1, [str(d) for d in field(result, "diagnostics")]
    msg = field(diags[0], "message")
    assert "string" in msg
    assert "bigint" in msg
    assert field(diags[0], "severity") == "error"
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_decimal_fk_to_bigint_gives_e210(tmp_path):
    result = compile_entities(
        tmp_path,
        [fk_entity("orders_dec", "cust_dec_id", "decimal(10,2)", "ref('customer')", ["id"])],
    )
    diags = e210s(result)
    assert len(diags) == 1, [str(d) for d in field(result, "diagnostics")]
    msg = field(diags[0], "message")
    assert "decimal" in msg
    assert "bigint" in msg
    assert field(diags[0], "severity") == "error"
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_fk_to_source_without_columns_accepted(tmp_path):
    result = compile_entities(
        tmp_path,
        [fk_entity("orders_src", "region_ref", "integer", "source('ext', 'regions')", ["region_id"])],
        sources=SOURCES,
    )
    assert e210s(result) == []
    assert errors(result) == [], [str(d) for d in errors(result)]
    assert field(result, "ok") is True
    assert field(result, "manifest") is not None


def test_all_together_two_e210(tmp_path):
    result = compile_entities(
        tmp_path,
        [
            fk_entity("orders_int", "cust_int_id", "integer", "ref('customer')", ["id"]),
            fk_entity("orders_str", "cust_str_id", "string", "ref('customer')", ["id"]),
            fk_entity("orders_dec", "cust_dec_id", "decimal(10,2)", "ref('customer')", ["id"]),
            fk_entity("orders_src", "region_ref", "integer", "source('ext', 'regions')", ["region_id"]),
        ],
        sources=SOURCES,
    )
    diags = e210s(result)
    assert len(diags) == 2, [str(d) for d in field(result, "diagnostics")]
    msgs = [field(d, "message") for d in diags]
    assert any("string" in m and "bigint" in m for m in msgs), msgs
    assert any("decimal" in m and "bigint" in m for m in msgs), msgs
    for m in msgs:
        assert "cust_int_id" not in m
        assert "region_ref" not in m