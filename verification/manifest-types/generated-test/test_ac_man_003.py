# hotdocs-criterion: sha256:e5ab42394f31ffd8f796dbbba99cc5f2a25364e7b78e7c906af78e2c1f376775
import os

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(unique_id, name):
    return manifest_types.Node(
        unique_id=unique_id,
        resource_type="entity",
        package="p",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        original_file_path="models/" + name + ".yml",
    )


def make_manifest():
    nodes = {}
    # Insert "entity.p.b" first so that sorted output is actually exercised.
    nodes["entity.p.b"] = make_node("entity.p.b", "b")
    nodes["entity.p.a"] = make_node("entity.p.a", "a")
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_man_003_write_read_roundtrip_deterministic(tmp_path):
    m = make_manifest()

    path1 = tmp_path / "x" / "manifest.json"
    path2 = tmp_path / "y" / "z" / "manifest.json"
    assert not path1.parent.exists()
    assert not path2.parent.exists()

    manifest_types.write_manifest(m, str(path1))
    manifest_types.write_manifest(m, str(path2))

    assert path1.is_file()
    assert path2.is_file()

    data1 = path1.read_bytes()
    data2 = path2.read_bytes()

    # Byte-identical output.
    assert data1 == data2

    # Ends with a newline.
    assert data1.endswith(b"\n")

    # "entity.p.a" is listed before "entity.p.b".
    text = data1.decode("utf-8")
    idx_a = text.find('"entity.p.a"')
    idx_b = text.find('"entity.p.b"')
    assert idx_a != -1
    assert idx_b != -1
    assert idx_a < idx_b

    # read_manifest returns the manifest that was written.
    back = manifest_types.read_manifest(str(path1))
    assert back == m
    back_nodes = field(back, "nodes")
    assert set(back_nodes.keys()) == {"entity.p.a", "entity.p.b"}
    assert field(back_nodes["entity.p.a"], "name") == "a"
    assert field(back_nodes["entity.p.b"], "name") == "b"


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = tmp_path / "nope" / "manifest.json"
    assert not os.path.exists(str(missing))
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))
    assert isinstance(excinfo.value, ValueError)
    assert str(missing) in str(excinfo.value)