# hotdocs-criterion: sha256:276a9e5cd4a8a0bbedf057fde65d870764a0db3b770d33fad46f64f3ad5218fc
"""AC-FMOD-002: logical types of shape fields accept and write what Models.md says,
and enforce length, NUL, ranges, precision/scale, finiteness, offsets,
accepted_values (also as enum in the JSON schema), without echoing the value."""

import dataclasses
import importlib.util
import json
import math
import os
import sys
import uuid as uuid_mod
from pathlib import Path

import pydantic
import pytest

import fastapi_models


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_roots():
    roots = []
    starts = []
    try:
        starts.append(Path(fastapi_models.__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path(__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path(os.getcwd()).resolve() / "x")
    except Exception:
        pass
    for start in starts:
        for p in start.parents:
            if p not in roots:
                roots.append(p)
    return roots


def _find_dependency_path(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        bases = []
        if root.name == "gen":
            bases.append(root / slug)
        bases.append(root / "gen" / slug)
        for base in bases:
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _dependency(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    path = _find_dependency_path(slug)
    if path is None:
        return None
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


# Fallback stand-ins with every documented field, used only when the real
# dependency modules cannot be located.
@dataclasses.dataclass
class _Field:
    name: str
    type: object = None
    shape: object = None
    list: bool = False
    nullable: bool = False
    required: bool = True
    accepted_values: object = None
    min: object = None
    max: object = None


@dataclasses.dataclass
class _Shape:
    name: str
    fields: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class _Api:
    title: str
    user: object = None
    max_body_bytes: int = 1048576
    missing: dict = dataclasses.field(default_factory=dict)
    shapes: list = dataclasses.field(default_factory=list)
    endpoints: list = dataclasses.field(default_factory=list)


@dataclasses.dataclass
class _Manifest:
    metadata: dict
    project_name: object
    target_name: object
    adapter_type: object
    defaults: dict = dataclasses.field(default_factory=dict)
    nodes: dict = dataclasses.field(default_factory=dict)
    api: object = None


ALL_FIELDS = [
    ("s3", "string(3)"),
    ("small", "smallint"),
    ("big", "bigint"),
    ("dec0", "decimal(4,0)"),
    ("dec2", "decimal(4,2)"),
    ("flt", "float64"),
    ("flag", "boolean"),
    ("day", "date"),
    ("clock", "time"),
    ("ts", "timestamp"),
    ("tstz", "timestamp_tz"),
    ("uid", "uuid"),
    ("doc", "json"),
]


def _api_dict():
    return {
        "title": "shop",
        "shapes": [
            {
                "name": "All",
                "fields": [
                    {"name": n, "type": t, "required": False} for n, t in ALL_FIELDS
                ],
            },
            {
                "name": "Lim",
                "fields": [
                    {"name": "side", "type": "string", "accepted_values": ["fan", "soup"]},
                    {"name": "n", "type": "integer", "min": 1, "max": 9},
                ],
            },
        ],
        "endpoints": [],
    }


def _api():
    api_types = _dependency("api-types", "api_from_dict")
    if api_types is not None:
        return api_types.api_from_dict(_api_dict())
    d = _api_dict()
    shapes = [
        _Shape(name=s["name"], fields=[_Field(**f) for f in s["fields"]])
        for s in d["shapes"]
    ]
    return _Api(title=d["title"], shapes=shapes, endpoints=[])


def _manifest_dict():
    return {
        "metadata": {
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }


def _manifest():
    manifest_types = _dependency("manifest-types", "manifest_from_dict")
    if manifest_types is not None:
        return manifest_types.manifest_from_dict(_manifest_dict())
    return _Manifest(**_manifest_dict())


@pytest.fixture(scope="module")
def models(tmp_path_factory):
    source = fastapi_models.models_source(_api(), _manifest())
    directory = tmp_path_factory.mktemp("fmod_models")
    name = "fmod_models_" + uuid_mod.uuid4().hex
    path = directory / (name + ".py")
    path.write_text(source, encoding="utf-8")
    return load_module(str(path), name)


UID = "12345678-1234-5678-1234-567812345678"


def _roundtrip(cls, payload_text):
    obj = cls.model_validate_json(payload_text)
    return json.loads(obj.model_dump_json(by_alias=True, exclude_unset=True))


def test_values_round_trip(models):
    text = (
        '{"s3": "abc", "small": 32767, "big": 9223372036854775807, '
        '"dec0": 9999, "dec2": "12.30", "flt": 1.5, "flag": true, '
        '"day": "2026-01-02", "clock": "10:00:00", '
        '"ts": "2026-01-02T10:00:00", "tstz": "2026-01-02T10:00:00-05:00", '
        '"uid": "' + UID + '", "doc": {"a": [1]}}'
    )
    out = _roundtrip(models.All, text)
    assert out == {
        "s3": "abc",
        "small": 32767,
        "big": 9223372036854775807,
        "dec0": 9999,
        "dec2": "12.30",
        "flt": 1.5,
        "flag": True,
        "day": "2026-01-02",
        "clock": "10:00:00",
        "ts": "2026-01-02T10:00:00",
        "tstz": "2026-01-02T15:00:00Z",
        "uid": UID,
        "doc": {"a": [1]},
    }
    assert isinstance(out["dec2"], str)


def test_lim_accepts_valid(models):
    out = _roundtrip(models.Lim, '{"side": "soup", "n": 9}')
    assert out == {"side": "soup", "n": 9}
    out = _roundtrip(models.Lim, '{"side": "fan", "n": 1}')
    assert out == {"side": "fan", "n": 1}


@pytest.mark.parametrize(
    "text",
    [
        '{"s3": "abcd"}',
        '{"s3": "a\\u0000b"}',
        '{"small": 32768}',
        '{"big": 9223372036854775808}',
        '{"dec0": 10000}',
        '{"dec2": "123.45"}',
        '{"dec2": "1.234"}',
        '{"flt": NaN}',
        '{"ts": "2026-01-02T10:00:00+01:00"}',
        '{"tstz": "2026-01-02T10:00:00"}',
    ],
)
def test_all_refuses(models, text):
    with pytest.raises(pydantic.ValidationError):
        models.All.model_validate_json(text)


def test_float_nan_refused_from_python(models):
    with pytest.raises(pydantic.ValidationError):
        models.All.model_validate({"flt": math.nan})


def test_side_zebra_refused_without_value_in_msg(models):
    with pytest.raises(pydantic.ValidationError) as info:
        models.Lim.model_validate_json('{"side": "zebra", "n": 5}')
    errors = info.value.errors()
    assert errors
    for error in errors:
        msg = error["msg"] if isinstance(error, dict) else getattr(error, "msg")
        assert "zebra" not in str(msg)


@pytest.mark.parametrize("n", [0, 10])
def test_n_out_of_range_refused(models, n):
    with pytest.raises(pydantic.ValidationError):
        models.Lim.model_validate_json('{"side": "fan", "n": ' + str(n) + "}")


def _find_enum(schema, node, seen=0):
    if seen > 10 or not isinstance(node, dict):
        return None
    if "enum" in node:
        return node["enum"]
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        target = schema
        for part in ref[2:].split("/"):
            target = target[part]
        found = _find_enum(schema, target, seen + 1)
        if found is not None:
            return found
    for key in ("allOf", "anyOf", "oneOf"):
        for sub in node.get(key, []) or []:
            found = _find_enum(schema, sub, seen + 1)
            if found is not None:
                return found
    return None


def test_lim_json_schema_enum(models):
    schema = models.Lim.model_json_schema()
    side = schema["properties"]["side"]
    assert _find_enum(schema, side) == ["fan", "soup"]