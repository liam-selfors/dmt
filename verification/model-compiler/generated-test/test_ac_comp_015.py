import dataclasses
import os

import model_compiler


# ---------------------------------------------------------------------------
# Local stand-ins for dependency data types, with exactly the documented
# fields in the documented order.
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
        defaults={"schema": "main", "enforcement": "auto",
                  "strict_constraints": False, "audit_schema": "main"},
        models={},
        lint={},
        quoting={"identifier": False},
        on_apply_start=[],
        on_apply_end=[],
    )


def _target():
    return TargetConfig(
        profile_name="shop",
        target_name="dev",
        type="duckdb",
        schema="main",
        database=None,
        threads=4,
        credentials={"path": "dev.duckdb"},
    )


def _doc(tmp_path, entity_name, expression):
    rel_path = "models/%s.yml" % entity_name
    abs_path = os.path.join(str(tmp_path), "models", "%s.yml" % entity_name)
    data = {
        "version": 1,
        "entities": [
            {
                "name": entity_name,
                "columns": [
                    {"name": "id", "type": "bigint", "primary_key": True},
                    {"name": "amount", "type": "decimal(18,2)"},
                    {"name": "status", "type": "string"},
                ],
                "checks": [{"expression": expression}],
            }
        ],
    }
    ref = ModelFileRef(package="shop", path=abs_path, rel_path=rel_path,
                       model_path="models", rel_dir="")
    return RawDocument(ref=ref, data=data, positions=_positions(data))


GOOD = "amount >= 0 and status in ('a', 'b')"
TYPO = "amout > 0"
BROKEN = "amount >>> 1 ((("


def _diags_for(result, entity_name):
    uid = "entity.shop.%s" % entity_name
    rel = "models/%s.yml" % entity_name
    out = []
    for d in field(result, "diagnostics"):
        if field(d, "node") == uid or field(d, "path") == rel:
            out.append(d)
    return out


def test_check_expressions_parse_and_column_validation(tmp_path):
    (tmp_path / "models").mkdir()
    docs = [
        _doc(tmp_path, "good_checks", GOOD),
        _doc(tmp_path, "typo_checks", TYPO),
        _doc(tmp_path, "broken_checks", BROKEN),
    ]
    result = model_compiler.compile_documents(docs, _project(tmp_path), _target())

    all_diags = field(result, "diagnostics")
    rendered = [str(d) for d in all_diags]

    # First: accepted -- no E211/E216 attributed to it.
    good = _diags_for(result, "good_checks")
    assert not [d for d in good if field(d, "code") in ("E211", "E216")], rendered
    assert not [d for d in good if field(d, "severity") == "error"], rendered

    # Second: E211 naming 'amout'.
    typo = _diags_for(result, "typo_checks")
    e211 = [d for d in typo if field(d, "code") == "E211"]
    assert e211, rendered
    assert any("amout" in field(d, "message") for d in e211), rendered
    assert all(field(d, "severity") == "error" for d in e211)

    # Third: E216 parse failure.
    broken = _diags_for(result, "broken_checks")
    e216 = [d for d in broken if field(d, "code") == "E216"]
    assert e216, rendered
    assert all(field(d, "severity") == "error" for d in e216)

    # Errors present -> not ok, no manifest.
    assert field(result, "ok") is False
    assert field(result, "manifest") is None


def test_valid_check_alone_compiles(tmp_path):
    (tmp_path / "models").mkdir()
    docs = [_doc(tmp_path, "good_checks", GOOD)]
    result = model_compiler.compile_documents(docs, _project(tmp_path), _target())
    rendered = [str(d) for d in field(result, "diagnostics")]
    assert field(result, "ok") is True, rendered
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    node = nodes["entity.shop.good_checks"]
    checks = field(node, "checks")
    assert len(checks) == 1
    assert field(checks[0], "expression") == GOOD
    assert not [d for d in field(result, "diagnostics")
                if field(d, "code") in ("E211", "E216")]