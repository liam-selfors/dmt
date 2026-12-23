# hotdocs-criterion: sha256:0d96f0b21c3e14ef05f917065524e29821fe06892fa0cc9efe3295171766a2ad
import hashlib
import json
import os
from pathlib import Path

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TEXT = "Größe ✓"
UID = "entity.p.n"


def _make_node():
    col = manifest_types.Column(name="a", type="bigint")
    return manifest_types.Node(
        unique_id=UID,
        resource_type="entity",
        package="p",
        name="n",
        database=None,
        schema="core",
        source_name=None,
        description=TEXT,
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[col],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/n.yml",
    )


def _make_manifest(node):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def test_ac_man_007_defaults():
    c = manifest_types.Column(name="c", type="bigint")
    fk = manifest_types.ForeignKey(
        name="f", columns=["a"], ref_unique_id="entity.p.x", referenced_columns=["id"]
    )
    ix = manifest_types.Index(name="i", columns=["a"])

    assert field(c, "nullable") is True
    assert field(c, "identity") is False
    assert field(fk, "optional") is False
    assert field(fk, "cardinality") == "many_to_one"
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "enforcement") == "auto"
    assert field(ix, "unique") is False


def test_ac_man_007_utf8_write_twice_and_checksum(tmp_path):
    node = _make_node()
    m = _make_manifest(node)

    existing = tmp_path / "existing"
    existing.mkdir()
    path = existing / "manifest.json"

    manifest_types.write_manifest(m, str(path))
    manifest_types.write_manifest(m, str(path))

    data = path.read_bytes()
    assert TEXT.encode("utf-8") in data
    assert b"\\u" not in data

    d = manifest_types.manifest_to_dict(m)
    node_dict = dict(d["nodes"][UID])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert manifest_types.node_checksum(node) == expected


def test_ac_man_007_read_errors_include_path(tmp_path):
    missing = tmp_path / "nope.json"
    with pytest.raises(manifest_types.ManifestFormatError) as ei:
        manifest_types.read_manifest(str(missing))
    assert str(missing) in str(ei.value)

    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(manifest_types.ManifestFormatError) as ei2:
        manifest_types.read_manifest(str(bad))
    assert str(bad) in str(ei2.value)