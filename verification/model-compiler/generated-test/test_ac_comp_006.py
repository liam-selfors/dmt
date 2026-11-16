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
    ref: object
    data: dict
    positions: dict


@dataclasses.dataclass
class ProjectConfig:
    name: str = "shop"
    version: str = "0.1.0"
    project_dir: str = "/tmp"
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


def _make(tmp_path, columns):
    # Lines laid out as the YAML text would be:
    # 1 version: 1
    # 2 entities:
    # 3   - name: things
    # 4     columns:
    # 5       - name: <c0>
    # 6         type: <t0>
    # 7       - name: <c1>
    # 8         type: <t1>
    # ...
    project_dir = str(tmp_path)
    rel_path = "models/things.yml"
    ref = ModelFileRef(
        package="shop",
        path=os.path.join(project_dir, "models", "things.yml"),
        rel_path=rel_path,
        model_path="models",
        rel_dir="",
    )
    data = {
        "version": 1,
        "entities": [
            {
                "name": "things",
                "columns": [{"name": n, "type": t} for n, t in columns],
            }
        ],
    }
    positions = {
        "": 1,
        "/version": 1,
        "/entities": 3,
        "/entities/0": 3,
        "/entities/0/name": 3,
        "/entities/0/columns": 5,
    }
    type_lines = {}
    for i, (n, t) in enumerate(columns):
        name_line = 5 + 2 * i
        positions["/entities/0/columns/%d" % i] = name_line
        positions["/entities/0/columns/%d/name" % i] = name_line
        positions["/entities/0/columns/%d/type" % i] = name_line + 1
        type_lines[n] = name_line + 1
    doc = RawDocument(ref=ref, data=data, positions=positions)
    project = ProjectConfig(project_dir=project_dir)
    return doc, project, TargetConfig(), rel_path, type_lines


def test_valid_types_are_stored_canonically(tmp_path):
    doc, project, target, _, _ = _make(
        tmp_path, [("code", "VARCHAR(20)"), ("amount", "number(10,2)")]
    )
    result = model_compiler.compile_documents([doc], project, target)
    diags = list(field(result, "diagnostics"))
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in diags]
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.things"]
    cols = {field(c, "name"): field(c, "type") for c in field(node, "columns")}
    assert cols["code"] == "string(20)"
    assert cols["amount"] == "decimal(10,2)"


def test_invalid_type_gives_e205_at_type_line(tmp_path):
    doc, project, target, rel_path, type_lines = _make(
        tmp_path,
        [("code", "VARCHAR(20)"), ("amount", "number(10,2)"), ("cnt", "integr")],
    )
    result = model_compiler.compile_documents([doc], project, target)
    diags = list(field(result, "diagnostics"))
    e205 = [d for d in diags if field(d, "code") == "E205"]
    assert len(e205) == 1, [str(d) for d in diags]
    d = e205[0]
    assert field(d, "severity") == "error"
    assert field(d, "line") == type_lines["cnt"] == 10
    assert field(d, "path") == rel_path
    assert "integr" in field(d, "message")
    assert field(result, "manifest") is None