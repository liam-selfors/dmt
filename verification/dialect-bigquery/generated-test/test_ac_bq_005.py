# hotdocs-criterion: sha256:db423d5b47cde398ea99cb518d9c6a31fc3250634a5a354bfb375a3889f496c6
import importlib.util
import sys
from pathlib import Path

import dialect_bigquery


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(
        p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _column(name, type_text):
    return {
        "name": name,
        "type": type_text,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _node(physical_options):
    mt = _manifest_types()
    uid = "entity.shop.events"
    node_dict = {
        "unique_id": uid,
        "resource_type": "entity",
        "package": "shop",
        "name": "events",
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [_column("k", "integer"), _column("d", "date")],
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {"bigquery": physical_options},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/events.yml",
    }
    manifest_dict = {
        "metadata": mt.new_metadata(),
        "project_name": "shop",
        "target_name": "dev",
        "adapter_type": "bigquery",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {uid: node_dict},
    }
    manifest = mt.manifest_from_dict(manifest_dict)
    return manifest, field(manifest, "nodes")[uid]


RANGE_OPTS = {
    "partition_by": {"field": "k", "range": {"start": 0, "end": 100, "interval": 10}},
    "labels": {"team": "fin"},
}
DATE_OPTS = {"partition_by": {"field": "d"}}
INVALID_OPTS = {
    "partition_by": {"field": "d", "granularity": "week"},
    "cluster_by": ["a", "b", "c", "d", "e"],
    "colour": 1,
}


def _create_sql(options):
    manifest, node = _node(options)
    d = dialect_bigquery.dialect()
    d.bind(manifest)
    statements = d.create_table(node, {})
    assert isinstance(statements, list) and statements
    return statements


def test_range_partition_and_labels_render():
    statements = _create_sql(RANGE_OPTS)
    create = statements[0]
    assert create.startswith("CREATE TABLE")
    assert " PARTITION BY RANGE_BUCKET(k, GENERATE_ARRAY(0, 100, 10))" in create
    assert 'labels=[("team", "fin")]' in create


def test_date_partition_renders_bare_field():
    statements = _create_sql(DATE_OPTS)
    create = statements[0]
    assert " PARTITION BY d" in create
    assert "DATE_TRUNC" not in create
    assert "TIMESTAMP_TRUNC" not in create
    assert "DATETIME_TRUNC" not in create


def test_valid_options_accepted():
    d = dialect_bigquery.dialect()
    assert list(d.validate_physical(RANGE_OPTS)) == []
    assert list(d.validate_physical(DATE_OPTS)) == []


def test_invalid_options_give_three_messages():
    d = dialect_bigquery.dialect()
    messages = list(d.validate_physical(INVALID_OPTS))
    assert len(messages) == 3, messages
    for name in ("granularity", "cluster_by", "colour"):
        assert any(name in m for m in messages), (name, messages)
    assert any(m == "unknown physical option colour" for m in messages), messages
    remaining = [m for m in messages if m != "unknown physical option colour"]
    assert len(remaining) == 2
    assert any("granularity" in m and " must be " in m for m in remaining), remaining
    assert any("cluster_by" in m and " must be " in m for m in remaining), remaining