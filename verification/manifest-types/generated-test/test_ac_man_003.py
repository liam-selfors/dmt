# hotdocs-criterion: sha256:161eb7026ca287ce62fd088ffe50858c516bdc229b83fa418ba3a2825dd59726
"""AC-MAN-003: write_manifest is deterministic and round-trips through read_manifest.

Covers: R-MAN-003
"""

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
        columns=[
            manifest_types.Column(name="id", type="bigint", nullable=False),
        ],
        primary_key=manifest_types.KeyConstraint(
            name="pk_" + name, columns=["id"], enforcement="auto"
        ),
        original_file_path="models/" + name + ".yml",
    )


def _manifest():
    nodes = {}
    # Insert "b" before "a" so ordering in the file must come from sorting.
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


def test_ac_man_003_deterministic_write_and_round_trip(tmp_path):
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

    # Both files are byte-identical.
    assert data1 == data2

    # They end with a newline.
    assert data1.endswith(b"\n")

    # "entity.p.a" is listed before "entity.p.b".
    text = data1.decode("utf-8")
    ia = text.find('"entity.p.a"')
    ib = text.find('"entity.p.b"')
    assert ia != -1
    assert ib != -1
    assert ia < ib

    # The read manifest equals the original.
    read_back = manifest_types.read_manifest(str(path1))
    assert read_back == m
    nodes = field(read_back, "nodes")
    assert set(nodes.keys()) == {"entity.p.a", "entity.p.b"}


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = tmp_path / "nope" / "manifest.json"
    assert not os.path.exists(str(missing))

    with pytest.raises(manifest_types.ManifestFormatError):
        manifest_types.read_manifest(str(missing))

    assert issubclass(manifest_types.ManifestFormatError, ValueError)