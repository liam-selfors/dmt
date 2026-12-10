# hotdocs-criterion: sha256:7f28698d9fad504df5622f2e96d237d5687f40f0efc0ad3182ec10b42655dbbc
import importlib.util
import os
import sys
from pathlib import Path

import dialect_bigquery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _column(name, type_text):
    return {
        "name": name, "type": type_text, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(options):
    mt = _manifest_types()
    uid = "entity.shop.events"
    manifest = mt.manifest_from_dict({
        "metadata": {"dmt_schema_version": 1, "dmt_version": "0.1.0",
                     "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        "project_name": "shop", "target_name": "dev", "adapter_type": "bigquery",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {uid: {
            "unique_id": uid, "resource_type": "entity", "package": "shop",
            "name": "events", "database": None, "schema": "core",
            "source_name": None, "description": "", "subject_area": None,
            "tags": [], "owner": None, "meta": {},
            "columns": [_column("k", "integer"), _column("d", "date")],
            "primary_key": None, "unique_keys": [], "foreign_keys": [],
            "checks": [], "indexes": [], "physical": {"bigquery": options},
            "grants": [], "renamed_from": None,
            "original_file_path": "models/events.yml",
        }},
    })
    return field(manifest, "nodes")[uid]


def _create_table_sql(options):
    d = dialect_bigquery.dialect()
    node = _node(options)
    d.bind(field(_manifest_holder(node), "manifest")) if False else None
    statements = d.create_table(node, {})
    assert isinstance(statements, list) and statements
    create = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(create) == 1, statements
    return create[0]


def _manifest_holder(node):  # pragma: no cover - unused helper
    return {"manifest": None}


FIRST = {"partition_by": {"field": "k", "range": {"start": 0, "end": 100, "interval": 10}},
         "labels": {"team": "fin"}}
SECOND = {"partition_by": {"field": "d"}}
INVALID = {"partition_by": {"field": "d", "granularity": "week"},
           "cluster_by": ["a", "b", "c", "d", "e"], "colour": 1}


def test_range_partition_and_labels_render():
    sql = _create_table_sql(FIRST)
    assert " PARTITION BY RANGE_BUCKET(k, GENERATE_ARRAY(0, 100, 10))" in sql
    assert 'labels=[("team", "fin")]' in sql


def test_date_partition_default_day_renders_bare_field():
    sql = _create_table_sql(SECOND)
    assert " PARTITION BY d" in sql
    assert "DATE_TRUNC" not in sql
    assert "RANGE_BUCKET" not in sql


def test_valid_options_validate_cleanly():
    d = dialect_bigquery.dialect()
    assert list(d.validate_physical(FIRST)) == []
    assert list(d.validate_physical(SECOND)) == []


def test_invalid_options_give_three_messages():
    d = dialect_bigquery.dialect()
    messages = list(d.validate_physical(INVALID))
    assert len(messages) == 3, messages
    assert all(isinstance(m, str) for m in messages)
    assert sum(1 for m in messages if "granularity" in m) == 1, messages
    assert sum(1 for m in messages if "cluster_by" in m) == 1, messages
    colour = [m for m in messages if "colour" in m]
    assert colour == ["unknown physical option colour"], messages
    cluster = [m for m in messages if "cluster_by" in m][0]
    assert "must be" in cluster
    gran = [m for m in messages if "granularity" in m][0]
    assert "must be" in gran