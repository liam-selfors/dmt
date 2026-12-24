# hotdocs-criterion: sha256:9c03ef3ede77c321e321a701b1b5a563b63aa320724a9060880d5180ade590b4
import os

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node_dict(unique_id, name):
    return {
        "unique_id": unique_id,
        "resource_type": "entity",
        "package": "p",
        "name": name,
        "database": None,
        "schema": "core",
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": [
            {
                "name": "id",
                "type": "bigint",
                "nullable": False,
                "default": None,
                "identity": False,
                "description": "",
                "classification": None,
                "tags": [],
                "accepted_values": None,
                "meta": {},
                "renamed_from": None,
            }
        ],
        "primary_key": {"name": "pk_" + name, "columns": ["id"], "enforcement": "auto"},
        "unique_keys": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": "models/" + name + ".yml",
    }


def _manifest():
    nodes = {}
    nodes["entity.p.b"] = _node_dict("entity.p.b", "b")
    nodes["entity.p.a"] = _node_dict("entity.p.a", "a")
    d = {
        "metadata": manifest_types.new_metadata(),
        "project_name": "p",
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": nodes,
    }
    return manifest_types.manifest_from_dict(d)


def test_ac_man_003_write_read_roundtrip_deterministic(tmp_path):
    m = _manifest()
    path1 = os.path.join(str(tmp_path), "x", "manifest.json")
    path2 = os.path.join(str(tmp_path), "y", "z", "manifest.json")

    manifest_types.write_manifest(m, path1)
    manifest_types.write_manifest(m, path2)

    assert os.path.isfile(path1)
    assert os.path.isfile(path2)

    with open(path1, "rb") as f:
        data1 = f.read()
    with open(path2, "rb") as f:
        data2 = f.read()

    assert data1 == data2
    assert data1.endswith(b"\n")

    text = data1.decode("utf-8")
    pos_a = text.index('"entity.p.a"')
    pos_b = text.index('"entity.p.b"')
    assert pos_a < pos_b

    back = manifest_types.read_manifest(path1)
    assert back == m
    assert set(field(back, "nodes").keys()) == {"entity.p.a", "entity.p.b"}


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = os.path.join(str(tmp_path), "nope", "manifest.json")
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(missing)
    assert isinstance(excinfo.value, ValueError)
    assert missing in str(excinfo.value)