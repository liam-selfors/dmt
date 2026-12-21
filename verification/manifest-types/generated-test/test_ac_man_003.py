# hotdocs-criterion: sha256:6db2570768989d44ed37e56a69d1df7469482ce6b90e73c3ae4fc6c9f52543e9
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


def _manifest():
    nodes = {}
    # Insert "b" before "a" deliberately so ordering must come from the writer.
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


def test_ac_man_003_write_read_roundtrip_deterministic(tmp_path):
    m = _manifest()
    path_x = tmp_path / "x" / "manifest.json"
    path_y = tmp_path / "y" / "manifest.json"
    assert not path_x.parent.exists()
    assert not path_y.parent.exists()

    manifest_types.write_manifest(m, str(path_x))
    manifest_types.write_manifest(m, str(path_y))

    assert path_x.is_file()
    assert path_y.is_file()

    data_x = path_x.read_bytes()
    data_y = path_y.read_bytes()

    # Byte-identical
    assert data_x == data_y
    # Ends with a newline
    assert data_x.endswith(b"\n")

    # "entity.p.a" listed before "entity.p.b"
    text = data_x.decode("utf-8")
    pos_a = text.index('"entity.p.a"')
    pos_b = text.index('"entity.p.b"')
    assert pos_a < pos_b

    # Read back equals the original
    read = manifest_types.read_manifest(str(path_x))
    assert read == m
    assert manifest_types.manifest_to_dict(read) == manifest_types.manifest_to_dict(m)
    read_nodes = field(read, "nodes")
    assert set(read_nodes.keys()) == {"entity.p.a", "entity.p.b"}


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = tmp_path / "nowhere" / "manifest.json"
    assert not missing.exists()
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))
    assert isinstance(excinfo.value, ValueError)
    assert str(missing) in str(excinfo.value)