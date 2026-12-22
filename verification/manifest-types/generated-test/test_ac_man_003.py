# hotdocs-criterion: sha256:83272d3b1db51fa3e0157713d22f50897be59d8b9fdfb0b42ca01b600b3c9e05
"""AC-MAN-003: write_manifest is deterministic and round-trips via read_manifest."""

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
        database=None,
        schema="core",
        source_name=None,
        description="",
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


def test_ac_man_003_write_read_deterministic(tmp_path):
    original = _manifest()

    path1 = tmp_path / "x" / "manifest.json"
    path2 = tmp_path / "y" / "manifest.json"
    assert not path1.parent.exists()
    assert not path2.parent.exists()

    manifest_types.write_manifest(original, str(path1))
    manifest_types.write_manifest(original, str(path2))

    assert path1.is_file()
    assert path2.is_file()

    data1 = path1.read_bytes()
    data2 = path2.read_bytes()

    # Byte-identical output.
    assert data1 == data2

    # Ends with a newline.
    assert data1.endswith(b"\n")

    # Node "entity.p.a" listed before "entity.p.b".
    text = data1.decode("utf-8")
    idx_a = text.find('"entity.p.a"')
    idx_b = text.find('"entity.p.b"')
    assert idx_a != -1
    assert idx_b != -1
    assert idx_a < idx_b

    # Round trip: the read manifest equals the original.
    read_back = manifest_types.read_manifest(str(path1))
    assert read_back == _manifest_with_metadata(original)
    assert read_back == original

    nodes = field(read_back, "nodes")
    assert set(nodes.keys()) == {"entity.p.a", "entity.p.b"}
    assert field(nodes["entity.p.a"], "name") == "a"
    assert field(nodes["entity.p.b"], "name") == "b"


def _manifest_with_metadata(m):
    # Identity helper kept explicit: the original object is the reference.
    return m


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = tmp_path / "nope" / "manifest.json"
    assert not missing.exists()
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))
    assert isinstance(excinfo.value, ValueError)
    assert str(missing) in str(excinfo.value)