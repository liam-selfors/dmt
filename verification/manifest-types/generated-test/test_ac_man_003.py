# hotdocs-criterion: sha256:0b1a56283fae511320e37e4ca40bc67693471edb77c430d29d7b7d444faa50da
"""AC-MAN-003: write_manifest is deterministic, creates parent directories,
read_manifest round-trips, and a missing path raises ManifestFormatError."""

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_node(name):
    return manifest_types.Node(
        unique_id="entity.p." + name,
        resource_type="entity",
        package="p",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            manifest_types.Column(
                name="id",
                type="bigint",
                nullable=False,
                default=None,
                identity=False,
                description="",
                classification=None,
                tags=[],
                accepted_values=None,
                meta={},
                renamed_from=None,
            )
        ],
        primary_key=manifest_types.KeyConstraint(
            name="pk_" + name, columns=["id"], enforcement="auto"
        ),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def make_manifest():
    nodes = {}
    # Insert "b" before "a" so the writer must sort.
    nodes["entity.p.b"] = make_node("b")
    nodes["entity.p.a"] = make_node("a")
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_man_003_write_read_roundtrip_deterministic(tmp_path):
    manifest = make_manifest()

    path1 = tmp_path / "x" / "manifest.json"
    path2 = tmp_path / "y" / "z" / "manifest.json"
    assert not path1.parent.exists()
    assert not path2.parent.exists()

    manifest_types.write_manifest(manifest, str(path1))
    manifest_types.write_manifest(manifest, str(path2))

    assert path1.is_file()
    assert path2.is_file()

    data1 = path1.read_bytes()
    data2 = path2.read_bytes()

    # Byte-identical output.
    assert data1 == data2
    # Ends with a newline.
    assert data1.endswith(b"\n")

    # "entity.p.a" listed before "entity.p.b".
    text = data1.decode("utf-8")
    idx_a = text.find('"entity.p.a"')
    idx_b = text.find('"entity.p.b"')
    assert idx_a != -1
    assert idx_b != -1
    assert idx_a < idx_b

    # Read back equals the original.
    read_back = manifest_types.read_manifest(str(path1))
    assert read_back == manifest
    nodes = field(read_back, "nodes")
    assert set(nodes.keys()) == {"entity.p.a", "entity.p.b"}


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = tmp_path / "nope" / "manifest.json"
    assert not missing.exists()
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))
    assert isinstance(excinfo.value, ValueError)
    assert str(missing) in str(excinfo.value)