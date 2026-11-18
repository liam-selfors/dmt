# hotdocs-criterion: sha256:33a9f3036f86b87f16602a1b24a2929a53cb403e271689de80ea472d1989562a
import hashlib
import json
import os

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


DESCRIPTION = "Größe ✓"
UID = "entity.p.x"


def _build():
    col = manifest_types.Column(name="c", type="bigint")
    fk = manifest_types.ForeignKey(
        name="f",
        columns=["a"],
        ref_unique_id="entity.p.x",
        referenced_columns=["id"],
    )
    ix = manifest_types.Index(name="i", columns=["a"])
    node = manifest_types.Node(
        unique_id=UID,
        resource_type="entity",
        package="p",
        name="x",
        schema="core",
        description=DESCRIPTION,
        columns=[col],
        foreign_keys=[fk],
        indexes=[ix],
        original_file_path="models/x.yml",
    )
    manifest = manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )
    return col, fk, ix, node, manifest


def test_ac_man_007_defaults(tmp_path):
    col, fk, ix, node, manifest = _build()
    assert field(col, "nullable") is True
    assert field(col, "identity") is False
    assert field(fk, "optional") is False
    assert field(fk, "cardinality") == "many_to_one"
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "enforcement") == "auto"
    assert field(ix, "unique") is False


def test_ac_man_007_write_utf8_existing_dir(tmp_path):
    col, fk, ix, node, manifest = _build()
    existing = tmp_path / "existing"
    existing.mkdir()
    target = existing / "manifest.json"
    manifest_types.write_manifest(manifest, str(target))
    manifest_types.write_manifest(manifest, str(target))
    assert target.is_file()
    data = target.read_bytes()
    assert DESCRIPTION.encode("utf-8") in data
    assert b"\\u" not in data


def test_ac_man_007_checksum_canonical_utf8(tmp_path):
    col, fk, ix, node, manifest = _build()
    d = manifest_types.manifest_to_dict(manifest)
    node_dict = dict(d["nodes"][UID])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    assert DESCRIPTION in canonical
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert manifest_types.node_checksum(node) == expected


def test_ac_man_007_read_missing_file_error_has_path(tmp_path):
    missing = tmp_path / "nope.json"
    assert not missing.exists()
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))
    assert str(missing) in str(excinfo.value)


def test_ac_man_007_read_bad_json_error_has_path(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(bad))
    assert str(bad) in str(excinfo.value)
    assert issubclass(manifest_types.ManifestFormatError, ValueError)