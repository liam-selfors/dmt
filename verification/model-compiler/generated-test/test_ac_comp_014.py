import model_compiler

import dataclasses
from dataclasses import dataclass, field as dc_field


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
    name: str = "shop"
    version: str = "0.1.0"
    project_dir: str = "/"
    profile: str = "shop"
    model_paths: list = dc_field(default_factory=lambda: ["models"])
    target_path: str = "target"
    packages_install_path: str = "dmt_packages"
    vars: dict = dc_field(default_factory=dict)
    cli_vars: dict = dc_field(default_factory=dict)
    defaults: dict = dc_field(default_factory=lambda: {
        "schema": "main", "enforcement": "auto",
        "strict_constraints": False, "audit_schema": "main"})
    models: dict = dc_field(default_factory=dict)
    lint: dict = dc_field(default_factory=dict)
    quoting: dict = dc_field(default_factory=lambda: {"identifier": False})
    on_apply_start: list = dc_field(default_factory=list)
    on_apply_end: list = dc_field(default_factory=list)


@dataclass
class TargetConfig:
    profile_name: str = "shop"
    target_name: str = "dev"
    type: str = "duckdb"
    schema: str = "main"
    database: object = None
    threads: int = 4
    credentials: dict = dc_field(default_factory=lambda: {"path": "dev.duckdb"})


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


def _make_doc(tmp_path, with_bad_index):
    entity = {
        "name": "customer",
        "columns": [
            {"name": "Id", "type": "bigint"},
            {"name": "name", "type": "string"},
        ],
        "primary_key": ["id"],
        "unique_keys": [{"columns": ["NAME"]}],
    }
    if with_bad_index:
        entity["indexes"] = [{"columns": ["nme"]}]
    data = {"version": 1, "entities": [entity]}
    models_dir = tmp_path / "models"
    models_dir.mkdir(exist_ok=True)
    abs_path = models_dir / "customer.yml"
    ref = ModelFileRef(
        package="shop",
        path=str(abs_path),
        rel_path="models/customer.yml",
        model_path="models",
        rel_dir="",
    )
    return RawDocument(ref=ref, data=data, positions=_positions(data))


def _find_node(manifest):
    nodes = field(manifest, "nodes")
    items = nodes.values() if isinstance(nodes, dict) else nodes
    for node in items:
        if str(field(node, "name")).lower() == "customer":
            return node
    raise AssertionError("entity customer not found in manifest nodes")


def test_key_columns_stored_with_declared_spelling(tmp_path):
    project = ProjectConfig(project_dir=str(tmp_path))
    target = TargetConfig()
    doc = _make_doc(tmp_path, with_bad_index=False)

    result = model_compiler.compile_documents(
        [doc], project, target, repo_root=str(tmp_path))

    diags = field(result, "diagnostics")
    errors = [d for d in diags if field(d, "severity") == "error"]
    assert errors == [], [str(d) for d in errors]
    manifest = field(result, "manifest")
    assert manifest is not None

    node = _find_node(manifest)
    pk = field(node, "primary_key")
    assert pk is not None
    assert list(field(pk, "columns")) == ["Id"]

    uks = field(node, "unique_keys")
    assert len(uks) == 1
    assert list(field(uks[0], "columns")) == ["name"]


def test_index_on_unknown_column_gives_e211_naming_column(tmp_path):
    project = ProjectConfig(project_dir=str(tmp_path))
    target = TargetConfig()
    doc = _make_doc(tmp_path, with_bad_index=True)

    result = model_compiler.compile_documents(
        [doc], project, target, repo_root=str(tmp_path))

    diags = field(result, "diagnostics")
    e211 = [d for d in diags if field(d, "code") == "E211"]
    assert e211, [str(d) for d in diags]
    assert any("nme" in field(d, "message") for d in e211), \
        [field(d, "message") for d in e211]
    assert all(field(d, "severity") == "error" for d in e211)
    # Only the misspelt index column is reported; id/NAME match case-insensitively.
    for d in e211:
        assert "nme" in field(d, "message"), field(d, "message")
    assert field(result, "manifest") is None