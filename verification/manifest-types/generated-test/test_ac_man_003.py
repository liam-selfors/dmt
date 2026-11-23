# hotdocs-criterion: sha256:bca2356e5dc038cb422a65a9eeea18b44ffce0875cbc8b933636c8ecb42d891c
import os

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node(name):
    return manifest_types.Node(
        unique_id="entity.p." + name,
        resource_type="entity",
        package="p",
        name=name,
        schema="core",
        original_file_path="models/" + name + ".yml",
    )


def _manifest():
    nodes = {}
    # Insert "b" before "a" so ordering in the output must come from sorting.
    nodes["entity.p.b"] = _node("b")
    nodes["entity.p.a"] = _node("a")
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_man_003_write_read_roundtrip_deterministic(tmp_path):
    m = _manifest()
    path1 = tmp_path / "x" / "manifest.json"
    path2 = tmp_path / "y" / "manifest.json"
    assert not path1.parent.exists()
    assert not path2.parent.exists()

    manifest_types.write_manifest(m, str(path1))
    manifest_types.write_manifest(m, str(path2))

    assert path1.is_file()
    assert path2.is_file()

    data1 = path1.read_bytes()
    data2 = path2.read_bytes()
    assert data1 == data2
    assert data1.endswith(b"\n")

    text = data1.decode("utf-8")
    idx_a = text.find('"entity.p.a"')
    idx_b = text.find('"entity.p.b"')
    assert idx_a != -1
    assert idx_b != -1
    assert idx_a < idx_b

    read_back = manifest_types.read_manifest(str(path1))
    assert read_back == m
    assert set(field(read_back, "nodes").keys()) == {"entity.p.a", "entity.p.b"}


def test_ac_man_003_read_missing_raises(tmp_path):
    missing = tmp_path / "nope" / "manifest.json"
    assert not os.path.exists(str(missing))
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))
    assert isinstance(excinfo.value, ValueError)
    assert str(missing) in str(excinfo.value)