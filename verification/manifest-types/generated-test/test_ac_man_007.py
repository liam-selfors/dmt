# hotdocs-criterion: sha256:3cdaafb055ccdc54b423ecc381fd7e3867c6b5140c1114dc445d56be0060fea4
import hashlib
import json
from pathlib import Path

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


DESCRIPTION = "Größe ✓"


def _build_parts():
    col = manifest_types.Column(name="c", type="bigint")
    fk = manifest_types.ForeignKey(
        name="f",
        columns=["a"],
        ref_unique_id="entity.p.x",
        referenced_columns=["id"],
    )
    ix = manifest_types.Index(name="i", columns=["a"])
    return col, fk, ix


def _build_node(col, fk, ix):
    return manifest_types.Node(
        unique_id="entity.p.x",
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


def _build_manifest(node):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.p.x": node},
    )


def test_ac_man_007_defaults(tmp_path):
    col, fk, ix = _build_parts()
    assert field(col, "nullable") is True
    assert field(col, "identity") is False
    assert field(fk, "optional") is False
    assert field(fk, "cardinality") == "many_to_one"
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "enforcement") == "auto"
    assert field(ix, "unique") is False


def test_ac_man_007_utf8_write_twice_existing_dir(tmp_path):
    col, fk, ix = _build_parts()
    node = _build_node(col, fk, ix)
    m = _build_manifest(node)

    existing = tmp_path / "existing"
    existing.mkdir()
    path = existing / "manifest.json"

    manifest_types.write_manifest(m, str(path))
    manifest_types.write_manifest(m, str(path))

    data = path.read_bytes()
    assert DESCRIPTION.encode("utf-8") in data
    assert b"\\u" not in data


def test_ac_man_007_checksum_canonical_utf8(tmp_path):
    col, fk, ix = _build_parts()
    node = _build_node(col, fk, ix)
    m = _build_manifest(node)

    d = manifest_types.manifest_to_dict(m)
    node_dict = dict(d["nodes"]["entity.p.x"])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    assert manifest_types.node_checksum(node) == expected


def test_ac_man_007_read_missing_file_message_has_path(tmp_path):
    path = tmp_path / "nope.json"
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(path))
    assert str(path) in str(excinfo.value)


def test_ac_man_007_read_malformed_file_message_has_path(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(path))
    assert str(path) in str(excinfo.value)