# hotdocs-criterion: sha256:b8d8c18802dc3af3a6e45f0da339e8d19df19d9ebc6b16d974c6304d98dbde5a
import importlib.util
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
import pydantic

import fastapi_models


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(fastapi_models.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    if not path.is_file():
        path = base / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _build(mt, at):
    def column(name, type_, nullable, accepted_values=None):
        return mt.Column(
            name=name,
            type=type_,
            nullable=nullable,
            default=None,
            identity=False,
            description="",
            classification=None,
            tags=[],
            accepted_values=accepted_values,
            meta={},
            renamed_from=None,
        )

    node = mt.Node(
        unique_id="entity.shop.thing",
        resource_type="entity",
        package="shop",
        name="thing",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            column("id", "bigint", False),
            column("label", "string(3)", True, ["a"]),
            column("qty", "decimal(10,0)", True),
            column("seen", "timestamp_tz", True),
        ],
        primary_key=mt.KeyConstraint(name="pk_thing", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/thing.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.thing": node},
    )
    endpoint = at.Endpoint(
        name="list_thing",
        kind="list",
        method="get",
        path="/things",
        lookups=[],
        access="public",
        guard=None,
        entity="entity.shop.thing",
        columns=["label", "qty", "seen", "id"],
        filters=[],
        sort=[],
        page_size=50,
        parent=None,
    )
    api = at.Api(
        title="shop",
        user=None,
        max_body_bytes=1048576,
        missing={"entity.shop.thing": "unknown_thing"},
        shapes=[],
        endpoints=[endpoint],
    )
    return api, manifest


def test_ac_fmod_003_row_class_fields_lenient_and_serialized(tmp_path):
    mt = _dependency("manifest-types")
    at = _dependency("api-types")
    api, manifest = _build(mt, at)

    source = fastapi_models.models_source(api, manifest)
    assert isinstance(source, str)

    module_name = "fmod003_models_" + uuid.uuid4().hex
    module_path = tmp_path / (module_name + ".py")
    module_path.write_text(source, encoding="utf-8")
    models = load_module(str(module_path), module_name)

    row_cls = getattr(models, "list_thing_row")

    seen = datetime(2026, 11, 16, 10, 0, 0, tzinfo=timezone(timedelta(hours=-5)))
    row = row_cls.model_validate(
        {"label": "longer", "qty": Decimal("5"), "seen": seen, "id": 1}
    )
    text = row.model_dump_json(by_alias=True)
    data = json.loads(text)
    assert list(data.keys()) == ["label", "qty", "seen", "id"]
    assert data["label"] == "longer"
    assert isinstance(data["qty"], int) and not isinstance(data["qty"], bool)
    assert data["qty"] == 5
    assert isinstance(data["seen"], str)
    assert data["seen"].endswith("15:00:00Z")
    assert data["id"] == 1

    second = row_cls.model_validate(
        {"label": None, "qty": None, "seen": None, "id": 1}
    )
    second_data = json.loads(second.model_dump_json(by_alias=True))
    assert second_data["label"] is None
    assert second_data["qty"] is None
    assert second_data["seen"] is None
    assert second_data["id"] == 1

    with pytest.raises(pydantic.ValidationError):
        row_cls.model_validate(
            {"label": "a", "qty": Decimal("5"), "seen": seen, "id": None}
        )