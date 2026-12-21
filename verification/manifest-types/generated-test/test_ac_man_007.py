# hotdocs-criterion: sha256:6d7d9d6147c55fe25e2bd878f47899291b84d6da7828d410a7aa853843ca15dd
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
        schema="core",
        description="Größe ✓",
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
    # Defaults of fields not given at construction
    col = manifest_types.Column(name="c", type="bigint")
    fk = manifest_types.ForeignKey(
        name="f",
        columns=["a"],
        ref_unique_id="entity.p.x",
        referenced_columns=["id"],
    )
    idx = manifest_types.Index(name="i", columns=["a"])

    assert field(col, "nullable") is True
    assert field(col, "identity") is False
    assert field(fk, "optional") is False
    assert field(fk, "cardinality") == "many_to_one"
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "enforcement") == "auto"
    assert field(idx, "unique") is False

    # write_manifest twice into an already-existing directory
    node = _make_node()
    manifest = _make_manifest(node)
    existing = tmp_path / "existing"
    existing.mkdir()
    out = existing / "manifest.json"
    manifest_types.write_manifest(manifest, str(out))
    manifest_types.write_manifest(manifest, str(out))

    data = out.read_bytes()
    assert "Größe ✓".encode("utf-8") in data
    assert b"\\u" not in data

    # node_checksum over canonical UTF-8 JSON without original_file_path
    d = manifest_types.manifest_to_dict(manifest)
    node_dict = dict(d["nodes"]["entity.p.x"])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert manifest_types.node_checksum(node) == expected

    # read_manifest errors carry the path
    missing = tmp_path / "nope.json"
    with pytest.raises(manifest_types.ManifestFormatError) as exc_info:
        manifest_types.read_manifest(str(missing))
    assert str(missing) in str(exc_info.value)

    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    with pytest.raises(manifest_types.ManifestFormatError) as exc_info:
        manifest_types.read_manifest(str(broken))
    assert str(broken) in str(exc_info.value)