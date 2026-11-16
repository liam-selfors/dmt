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
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[],
        primary_key=None,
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
    path1 = os.path.join(str(tmp_path), "x", "manifest.json")
    path2 = os.path.join(str(tmp_path), "y", "z", "manifest.json")

    manifest_types.write_manifest(m, path1)
    manifest_types.write_manifest(m, path2)

    assert os.path.isfile(path1)
    assert os.path.isfile(path2)

    with open(path1, "rb") as f:
        b1 = f.read()
    with open(path2, "rb") as f:
        b2 = f.read()

    assert b1 == b2
    assert b1.endswith(b"\n")

    text = b1.decode("utf-8")
    ia = text.index('"entity.p.a"')
    ib = text.index('"entity.p.b"')
    assert ia < ib

    back = manifest_types.read_manifest(path1)
    assert back == m
    back_nodes = field(back, "nodes")
    assert set(back_nodes.keys()) == {"entity.p.a", "entity.p.b"}


def test_ac_man_003_read_missing_raises(tmp_path):
    missing = os.path.join(str(tmp_path), "nope", "manifest.json")
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(missing)
    assert isinstance(excinfo.value, ValueError)
    assert "manifest.json" in str(excinfo.value)