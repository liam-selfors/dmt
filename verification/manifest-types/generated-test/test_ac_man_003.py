# hotdocs-criterion: sha256:6db2570768989d44ed37e56a69d1df7469482ce6b90e73c3ae4fc6c9f52543e9
"""AC-MAN-003: write_manifest / read_manifest round trip and determinism (R-MAN-003)."""

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node(unique_id, name):
    return manifest_types.Node(
        unique_id=unique_id,
        resource_type="entity",
        package="p",
        name=name,
        schema="core",
        description="",
        columns=[
            manifest_types.Column(name="id", type="bigint", nullable=False),
        ],
        primary_key=manifest_types.KeyConstraint(
            name="pk_" + name, columns=["id"], enforcement="auto"
        ),
        original_file_path="models/" + name + ".yml",
    )


def _manifest():
    # Insert "entity.p.b" before "entity.p.a" so ordering must come from the writer.
    nodes = {}
    nodes["entity.p.b"] = _node("entity.p.b", "b")
    nodes["entity.p.a"] = _node("entity.p.a", "a")
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_man_003_write_read_round_trip(tmp_path):
    m = _manifest()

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

    assert data1 == data2
    assert data1.endswith(b"\n")

    text = data1.decode("utf-8")
    pos_a = text.find('"entity.p.a"')
    pos_b = text.find('"entity.p.b"')
    assert pos_a != -1
    assert pos_b != -1
    assert pos_a < pos_b

    read_back = manifest_types.read_manifest(str(path1))
    assert read_back == m
    assert set(field(read_back, "nodes").keys()) == {"entity.p.a", "entity.p.b"}


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = tmp_path / "nope" / "manifest.json"
    assert not missing.exists()

    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))

    assert isinstance(excinfo.value, ValueError)
    assert str(missing) in str(excinfo.value)