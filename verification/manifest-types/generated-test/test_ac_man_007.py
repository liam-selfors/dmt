import hashlib
import json
import os

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_node(description):
    return manifest_types.Node(
        unique_id="entity.p.x",
        resource_type="entity",
        package="p",
        name="x",
        schema="core",
        description=description,
        columns=[manifest_types.Column(name="id", type="bigint", nullable=False)],
        original_file_path="models/x.yml",
    )


def _make_manifest(node):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def test_ac_man_007_defaults_utf8_existing_dir_and_error_paths(tmp_path):
    # Defaults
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

    # UTF-8 output, written twice into an existing directory
    text = "Größe ✓"
    node = _make_node(text)
    m = _make_manifest(node)

    existing = tmp_path / "existing"
    os.makedirs(existing)
    out_path = existing / "manifest.json"
    manifest_types.write_manifest(m, str(out_path))
    manifest_types.write_manifest(m, str(out_path))

    data = out_path.read_bytes()
    assert text.encode("utf-8") in data
    assert b"\\u" not in data

    # Checksum over canonical, non-ASCII-escaped JSON
    d = manifest_types.manifest_to_dict(m)
    node_dict = dict(d["nodes"]["entity.p.x"])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert manifest_types.node_checksum(node) == expected

    # read_manifest errors carry the path
    missing = str(tmp_path / "nope.json")
    with pytest.raises(manifest_types.ManifestFormatError) as exc_info:
        manifest_types.read_manifest(missing)
    assert missing in str(exc_info.value)

    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(manifest_types.ManifestFormatError) as exc_info:
        manifest_types.read_manifest(str(bad))
    assert str(bad) in str(exc_info.value)