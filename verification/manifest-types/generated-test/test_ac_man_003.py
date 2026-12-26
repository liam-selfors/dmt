# hotdocs-criterion: sha256:74e7427e59e6a25c8a7b9b0e03470218c2282da8998ae24823279a461d07df56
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


def _build_manifest():
    nodes = {}
    # Insert b before a on purpose.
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
    m = _build_manifest()
    nodes = field(m, "nodes")
    assert "entity.p.a" in nodes and "entity.p.b" in nodes

    path1 = tmp_path / "x" / "manifest.json"
    path2 = tmp_path / "y" / "manifest.json"
    assert not path1.parent.exists()

    manifest_types.write_manifest(m, str(path1))
    manifest_types.write_manifest(m, str(path2))

    assert path1.is_file()
    assert path2.is_file()

    b1 = path1.read_bytes()
    b2 = path2.read_bytes()
    assert b1 == b2
    assert b1.endswith(b"\n")

    text = b1.decode("utf-8")
    ia = text.find('"entity.p.a"')
    ib = text.find('"entity.p.b"')
    assert ia != -1 and ib != -1
    assert ia < ib

    back = manifest_types.read_manifest(str(path1))
    assert back == m


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = tmp_path / "nope" / "manifest.json"
    assert not os.path.exists(str(missing))
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))
    assert isinstance(excinfo.value, ValueError)
    assert str(missing) in str(excinfo.value)