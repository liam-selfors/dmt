# hotdocs-criterion: sha256:dd3cf804ed896d49bed64d8d49ee244ced2c1d703b8d8032cd9a140ea619be18
"""AC-MAN-007: defaults, UTF-8 output without \\u escapes, write into an
existing directory, canonical node checksum, and ManifestFormatError paths."""

import hashlib
import json

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_node():
    return manifest_types.Node(
        unique_id="entity.p.x",
        resource_type="entity",
        package="p",
        name="x",
        database=None,
        schema="core",
        source_name=None,
        description="Größe ✓",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[manifest_types.Column(name="c", type="bigint")],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/x.yml",
    )


def _make_manifest(node):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(node, "unique_id"): node},
    )


def test_defaults():
    col = manifest_types.Column(name="c", type="bigint")
    fk = manifest_types.ForeignKey(
        name="f",
        columns=["a"],
        ref_unique_id="entity.p.x",
        referenced_columns=["id"],
    )
    ix = manifest_types.Index(name="i", columns=["a"])

    assert field(col, "nullable") is True
    assert field(col, "identity") is False
    assert field(fk, "optional") is False
    assert field(fk, "cardinality") == "many_to_one"
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "enforcement") == "auto"
    assert field(ix, "unique") is False


def test_write_manifest_utf8_into_existing_dir(tmp_path):
    node = _make_node()
    m = _make_manifest(node)
    target_dir = tmp_path / "existing"
    target_dir.mkdir()
    path = target_dir / "manifest.json"

    manifest_types.write_manifest(m, str(path))
    manifest_types.write_manifest(m, str(path))

    data = path.read_bytes()
    assert "Größe ✓".encode("utf-8") in data
    assert b"\\u" not in data


def test_node_checksum_canonical_json():
    node = _make_node()
    m = _make_manifest(node)
    d = manifest_types.manifest_to_dict(m)
    node_dict = dict(d["nodes"]["entity.p.x"])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    assert manifest_types.node_checksum(node) == expected


def test_read_manifest_missing_file_error_has_path(tmp_path):
    path = tmp_path / "nope.json"
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(path))
    assert str(path) in str(excinfo.value)


def test_read_manifest_bad_json_error_has_path(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(path))
    assert str(path) in str(excinfo.value)