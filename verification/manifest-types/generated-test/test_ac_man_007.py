# hotdocs-criterion: sha256:6879c87bde352e893e0c43e3d2b05bd63922028c89e775f538dbaed7b3a7bfb5
import hashlib
import json
import os

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_manifest(node):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def test_ac_man_007(tmp_path):
    col = manifest_types.Column(name="c", type="bigint")
    fk = manifest_types.ForeignKey(
        name="f",
        columns=["a"],
        ref_unique_id="entity.p.x",
        referenced_columns=["id"],
    )
    ix = manifest_types.Index(name="i", columns=["a"])

    # Defaults
    assert field(col, "nullable") is True
    assert field(col, "identity") is False
    assert field(fk, "optional") is False
    assert field(fk, "cardinality") == "many_to_one"
    assert field(fk, "on_delete") == "no_action"
    assert field(fk, "enforcement") == "auto"
    assert field(ix, "unique") is False

    text = "Größe ✓"
    node = manifest_types.Node(
        unique_id="entity.p.y",
        resource_type="entity",
        package="p",
        name="y",
        schema="core",
        description=text,
        columns=[col],
        foreign_keys=[fk],
        indexes=[ix],
        original_file_path="models/y.yml",
    )
    m = _build_manifest(node)

    existing = tmp_path / "existing"
    existing.mkdir()
    out = existing / "manifest.json"
    manifest_types.write_manifest(m, str(out))
    manifest_types.write_manifest(m, str(out))

    data = out.read_bytes()
    assert text.encode("utf-8") in data
    assert b"\\u" not in data

    # Checksum
    d = manifest_types.manifest_to_dict(m)
    node_dict = dict(field(d, "nodes")["entity.p.y"])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert manifest_types.node_checksum(node) == expected

    # Read errors include the path
    missing = str(tmp_path / "nope.json")
    with pytest.raises(manifest_types.ManifestFormatError) as ei:
        manifest_types.read_manifest(missing)
    assert missing in str(ei.value)

    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(manifest_types.ManifestFormatError) as ei2:
        manifest_types.read_manifest(str(bad))
    assert str(bad) in str(ei2.value)
    assert os.path.exists(str(bad))