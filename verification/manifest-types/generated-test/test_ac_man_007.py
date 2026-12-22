# hotdocs-criterion: sha256:6d7d9d6147c55fe25e2bd878f47899291b84d6da7828d410a7aa853843ca15dd
import hashlib
import json
import os

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UID = "entity.p.x"
DESCRIPTION = "Größe ✓"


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
    col, fk, ix, _node, _m = _build()
    assert field(col, "nullable") is True
    assert field(col, "identity") is False
    assert field(fk, "optional") is False
    assert field(fk, "cardinality") == "many_to_one"
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "enforcement") == "auto"
    assert field(ix, "unique") is False


def test_ac_man_007_write_utf8_twice_existing_dir(tmp_path):
    _col, _fk, _ix, _node, manifest = _build()
    existing = tmp_path / "existing"
    os.makedirs(str(existing))
    path = existing / "manifest.json"
    manifest_types.write_manifest(manifest, str(path))
    manifest_types.write_manifest(manifest, str(path))
    data = path.read_bytes()
    assert DESCRIPTION.encode("utf-8") in data
    assert b"\\u" not in data


def test_ac_man_007_checksum_canonical_utf8(tmp_path):
    _col, _fk, _ix, node, manifest = _build()
    d = manifest_types.manifest_to_dict(manifest)
    node_dict = dict(d["nodes"][UID])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert manifest_types.node_checksum(node) == expected


def test_ac_man_007_read_missing_file_error_has_path(tmp_path):
    path = str(tmp_path / "nope.json")
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(path)
    assert path in str(excinfo.value)


def test_ac_man_007_read_invalid_json_error_has_path(tmp_path):
    p = tmp_path / "bad.json"
    p.write_text("{", encoding="utf-8")
    path = str(p)
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(path)
    assert path in str(excinfo.value)