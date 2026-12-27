# hotdocs-criterion: sha256:1b46f64400c0e3dad88fb59fa69cc3ded96b835274a10949bc1b55fba4347df2
from dataclasses import dataclass, field as dc_field

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass
class ProjectConfig:
    name: str
    version: str = "0.1.0"
    project_dir: str = None
    profile: str = None
    model_paths: list = dc_field(default_factory=lambda: ["models"])
    fixture_paths: list = dc_field(default_factory=lambda: ["fixtures"])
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
    postgres: dict = dc_field(default_factory=dict)


@dataclass
class TargetConfig:
    profile_name: str
    target_name: str
    type: str
    schema: str
    database: str = None
    threads: int = 4
    credentials: dict = dc_field(default_factory=dict)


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
    scalar_texts: dict = dc_field(default_factory=dict)


C1 = "(email ~ '^[a-z]+$'::text)"
C2 = "((k)::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[]))"
C3 = "(status <> 'new'::shop.order_status)"
C4 = "k IN ('a', 'b')"
C5 = "(emial ~ '^a'::text)"
C6 = "k ~ (("


def _project(tmp_path):
    return ProjectConfig(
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
            "schema": "public",
            "enforcement": "auto",
            "strict_constraints": False,
            "audit_schema": "public",
            "constraint_validation": "immediate",
        },
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
        postgres={},
    )


def _postgres_target():
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="postgres",
        schema="public",
        database="shop",
        threads=4,
        credentials={"host": "localhost", "user": "u", "dbname": "shop", "port": 5432},
    )


def _duckdb_target():
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="public",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _doc(tmp_path, checks):
    path = tmp_path / "models" / "t.yml"
    ref = ModelFileRef(
        package="shop",
        path=str(path),
        rel_path="models/t.yml",
        model_path="models",
        rel_dir="",
    )
    entity = {
        "name": "t",
        "columns": [
            {"name": "email", "type": "string"},
            {"name": "k", "type": "string(5)"},
            {"name": "status", "type": "string"},
        ],
        "checks": [{"name": n, "expression": e} for n, e in checks],
    }
    data = {"version": 1, "entities": [entity]}
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 2,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
        "/entities/0/columns/0": 5,
        "/entities/0/columns/0/name": 5,
        "/entities/0/columns/0/type": 6,
        "/entities/0/columns/1": 7,
        "/entities/0/columns/1/name": 7,
        "/entities/0/columns/1/type": 8,
        "/entities/0/columns/2": 9,
        "/entities/0/columns/2/name": 9,
        "/entities/0/columns/2/type": 10,
        "/entities/0/checks": 12,
    }
    line = 12
    for i in range(len(checks)):
        positions["/entities/0/checks/" + str(i)] = line
        positions["/entities/0/checks/" + str(i) + "/name"] = line
        positions["/entities/0/checks/" + str(i) + "/expression"] = line + 1
        line += 2
    return RawDocument(ref=ref, data=data, positions=positions, scalar_texts={})


def _diags(result):
    return list(field(result, "diagnostics"))


def test_ac_comp_033(tmp_path):
    (tmp_path / "models").mkdir()
    project = _project(tmp_path)

    base_checks = [("c1", C1), ("c2", C2), ("c3", C3), ("c4", C4)]
    result = model_compiler.compile_documents(
        [_doc(tmp_path, base_checks)], project, _postgres_target(), repo_root=str(tmp_path)
    )
    diags = _diags(result)
    assert diags == [], [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.t"]
    got = {field(c, "name"): field(c, "expression") for c in field(node, "checks")}
    assert got == dict(base_checks)

    more = base_checks + [("c5", C5), ("c6", C6)]
    result2 = model_compiler.compile_documents(
        [_doc(tmp_path, more)], project, _postgres_target(), repo_root=str(tmp_path)
    )
    diags2 = _diags(result2)
    assert len(diags2) == 2, [str(d) for d in diags2]
    by_code = {field(d, "code"): d for d in diags2}
    assert sorted(by_code) == ["E211", "E216"], [str(d) for d in diags2]
    assert "emial" in field(by_code["E211"], "message")
    e216_msg = field(by_code["E216"], "message")
    assert "c6" in e216_msg
    assert "\n" not in e216_msg

    result3 = model_compiler.compile_documents(
        [_doc(tmp_path, [("c4", C4)])], project, _duckdb_target(), repo_root=str(tmp_path)
    )
    diags3 = _diags(result3)
    assert diags3 == [], [str(d) for d in diags3]