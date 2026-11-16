import dataclasses
from dataclasses import dataclass, field as dc_field

import model_compiler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


class _DictLike:
    def __getitem__(self, key):
        try:
            return getattr(self, key)
        except AttributeError:
            raise KeyError(key)

    def get(self, key, default=None):
        return getattr(self, key, default)

    def __contains__(self, key):
        return any(f.name == key for f in dataclasses.fields(self))

    def keys(self):
        return [f.name for f in dataclasses.fields(self)]


@dataclass(frozen=True)
class ModelFileRef(_DictLike):
    package: str
    path: str
    rel_path: str
    model_path: str
    rel_dir: str


@dataclass
class RawDocument(_DictLike):
    ref: ModelFileRef
    data: dict
    positions: dict


@dataclass
class ProjectConfig(_DictLike):
    name: str = "shop"
    version: str = "0.1.0"
    project_dir: str = "/tmp"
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
class TargetConfig(_DictLike):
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
    pos = {}
    counter = [1]

    def walk(value, pointer):
        pos[pointer] = counter[0]
        counter[0] += 1
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, pointer + "/" + _escape(k))
        elif isinstance(value, list):
            for i, v in enumerate(value):
                walk(v, pointer + "/" + str(i))

    walk(data, "")
    return pos


def _entity(name, extra_column):
    return {
        "name": name,
        "columns": [
            {"name": "id", "type": "bigint", "primary_key": True},
            extra_column,
        ],
    }


ACCEPTED = [
    ("e_zero", {"name": "c", "type": "integer", "default": "0"}),
    ("e_neg_dec", {"name": "c", "type": "decimal(10,2)", "default": "-1.5"}),
    ("e_str", {"name": "c", "type": "string", "default": "'it''s'"}),
    ("e_ts", {"name": "c", "type": "timestamp", "default": "CURRENT_TIMESTAMP"}),
    ("e_bool", {"name": "c", "type": "boolean", "default": "true"}),
]
BAD_DEFAULT = ("e_now", {"name": "c", "type": "timestamp", "default": "now()"})
BAD_IDENTITY = ("e_ident", {"name": "c", "type": "string", "identity": True})


def _doc(tmp_path, entities):
    data = {"version": 1, "entities": [_entity(n, c) for n, c in entities]}
    models = tmp_path / "models"
    models.mkdir(exist_ok=True)
    abs_path = str(models / "cols.yml")
    ref = ModelFileRef(package="shop", path=abs_path, rel_path="models/cols.yml",
                       model_path="models", rel_dir="")
    return RawDocument(ref=ref, data=data, positions=_positions(data))


def _project(tmp_path):
    return ProjectConfig(project_dir=str(tmp_path))


def _errors(result):
    return [d for d in field(result, "diagnostics")
            if field(d, "severity") == "error"]


def test_first_five_defaults_accepted(tmp_path):
    doc = _doc(tmp_path, ACCEPTED)
    result = model_compiler.compile_documents([doc], _project(tmp_path), TargetConfig())
    errors = _errors(result)
    assert errors == [], [str(e) for e in errors]
    assert field(result, "ok") is True
    manifest = field(result, "manifest")
    assert manifest is not None
    nodes = field(manifest, "nodes")
    for name, _ in ACCEPTED:
        assert "entity.shop." + name in nodes


def test_now_gives_e215_and_identity_on_string_gives_e213(tmp_path):
    doc = _doc(tmp_path, ACCEPTED + [BAD_DEFAULT, BAD_IDENTITY])
    result = model_compiler.compile_documents([doc], _project(tmp_path), TargetConfig())
    errors = _errors(result)
    codes = [field(e, "code") for e in errors]

    assert codes.count("E215") == 1, [str(e) for e in errors]
    assert codes.count("E213") == 1, [str(e) for e in errors]
    assert set(codes) == {"E215", "E213"}, [str(e) for e in errors]

    e215 = next(e for e in errors if field(e, "code") == "E215")
    e213 = next(e for e in errors if field(e, "code") == "E213")
    n215 = field(e215, "node")
    n213 = field(e213, "node")
    if n215 is not None:
        assert n215 == "entity.shop.e_now"
    else:
        assert "now()" in field(e215, "message")
    if n213 is not None:
        assert n213 == "entity.shop.e_ident"
    assert field(e215, "path") in (None, "models/cols.yml")
    assert field(e213, "path") in (None, "models/cols.yml")

    assert field(result, "ok") is False
    assert field(result, "manifest") is None