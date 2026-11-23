# hotdocs-criterion: sha256:9de41850d25e7f3d6f606ea0d5de72272211a318c51a50a6dbfa22be63b0199c
import hashlib
import json

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_manifest():
    node = manifest_types.Node(
        unique_id="entity.p.x",
        resource_type="entity",
        package="p",
        name="x",
        schema="core",
        description="Größe ✓",
        original_file_path="models/x.yml",
    )
    manifest = manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.p.x": node},
    )
    return node, manifest


def test_ac_man_007_defaults(tmp_path):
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


def test_ac_man_007_utf8_write_and_checksum(tmp_path):
    node, manifest = _build_manifest()

    target_dir = tmp_path / "existing"
    target_dir.mkdir()
    out = target_dir / "manifest.json"

    manifest_types.write_manifest(manifest, str(out))
    manifest_types.write_manifest(manifest, str(out))

    data = out.read_bytes()
    assert "Größe ✓".encode("utf-8") in data
    assert b"\\u" not in data

    d = manifest_types.manifest_to_dict(manifest)
    node_dict = dict(field(d, "nodes")["entity.p.x"])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    assert manifest_types.node_checksum(node) == expected


def test_ac_man_007_read_errors_include_path(tmp_path):
    missing = tmp_path / "nope.json"
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))
    assert str(missing) in str(excinfo.value)

    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo2:
        manifest_types.read_manifest(str(bad))
    assert str(bad) in str(excinfo2.value)