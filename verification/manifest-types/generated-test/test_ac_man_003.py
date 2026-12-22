# hotdocs-criterion: sha256:5ca422e0b1622efefb27d807eee920108abd066c6307546907a92f4a8d4c229b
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
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.p.b": _node("b"),
            "entity.p.a": _node("a"),
        },
    )


def test_ac_man_003_write_read_roundtrip_deterministic(tmp_path):
    m = _manifest()

    path_one = tmp_path / "x" / "manifest.json"
    path_two = tmp_path / "y" / "z" / "manifest.json"
    assert not path_one.parent.exists()
    assert not path_two.parent.exists()

    manifest_types.write_manifest(m, str(path_one))
    manifest_types.write_manifest(m, str(path_two))

    assert path_one.is_file()
    assert path_two.is_file()

    data_one = path_one.read_bytes()
    data_two = path_two.read_bytes()

    # Both files are byte-identical.
    assert data_one == data_two

    # Ends with a newline.
    assert data_one.endswith(b"\n")

    # "entity.p.a" is listed before "entity.p.b".
    text = data_one.decode("utf-8")
    idx_a = text.find('"entity.p.a"')
    idx_b = text.find('"entity.p.b"')
    assert idx_a != -1
    assert idx_b != -1
    assert idx_a < idx_b

    # The read manifest equals the original.
    read_back = manifest_types.read_manifest(str(path_one))
    assert read_back == m
    assert manifest_types.manifest_to_dict(read_back) == manifest_types.manifest_to_dict(m)
    assert set(field(read_back, "nodes").keys()) == {"entity.p.a", "entity.p.b"}


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = tmp_path / "nowhere" / "manifest.json"
    assert not os.path.exists(str(missing))

    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))

    assert isinstance(excinfo.value, ValueError)
    assert str(missing) in str(excinfo.value)