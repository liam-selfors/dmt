import os

import pytest

import manifest_types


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
        columns=[],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/%s.yml" % name,
    )


def _manifest():
    nodes = {}
    # Insert "b" before "a" deliberately so ordering must come from the writer.
    nodes["entity.p.b"] = _node("entity.p.b", "b")
    nodes["entity.p.a"] = _node("entity.p.a", "a")
    return manifest_types.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_man_003_write_read_roundtrip_deterministic(tmp_path):
    m = _manifest()
    path_x = os.path.join(str(tmp_path), "x", "manifest.json")
    path_y = os.path.join(str(tmp_path), "y", "sub", "manifest.json")

    manifest_types.write_manifest(m, path_x)
    manifest_types.write_manifest(m, path_y)

    assert os.path.isfile(path_x)
    assert os.path.isfile(path_y)

    with open(path_x, "rb") as f:
        data_x = f.read()
    with open(path_y, "rb") as f:
        data_y = f.read()

    assert data_x == data_y
    assert data_x.endswith(b"\n")

    text = data_x.decode("utf-8")
    idx_a = text.find('"entity.p.a"')
    idx_b = text.find('"entity.p.b"')
    assert idx_a != -1 and idx_b != -1
    assert idx_a < idx_b

    read = manifest_types.read_manifest(path_x)
    assert read == m
    assert manifest_types.manifest_to_dict(read) == manifest_types.manifest_to_dict(m)


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = os.path.join(str(tmp_path), "nope", "manifest.json")
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(missing)
    assert isinstance(excinfo.value, ValueError)
    assert missing in str(excinfo.value)