# hotdocs-criterion: sha256:bf3428681d4dec8f399af96ad6e3c69f4a7d6bf4870cb6a21be9cafb34e4631d
import hashlib
import json
import os

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _build_node(description):
    return manifest_types.Node(
        unique_id="entity.p.n",
        resource_type="entity",
        package="p",
        name="n",
        schema="core",
        description=description,
        original_file_path="models/n.yml",
    )


def _build_manifest(node):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(node, "unique_id"): node},
    )


def test_ac_man_007(tmp_path):
    # Defaults of fields not given at construction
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

    # write_manifest twice into an already existing directory
    text = "Größe ✓"
    node = _build_node(text)
    m = _build_manifest(node)

    existing = tmp_path / "existing"
    existing.mkdir()
    out = existing / "manifest.json"
    manifest_types.write_manifest(m, str(out))
    manifest_types.write_manifest(m, str(out))

    data = out.read_bytes()
    assert text.encode("utf-8") in data
    assert b"\\u" not in data

    # node_checksum over canonical UTF-8 JSON without original_file_path
    d = manifest_types.manifest_to_dict(m)
    node_dict = dict(d["nodes"]["entity.p.n"])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert manifest_types.node_checksum(node) == expected

    # read_manifest errors include the path
    missing = tmp_path / "nope.json"
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))
    assert str(missing) in str(excinfo.value)

    broken = tmp_path / "broken.json"
    broken.write_text("{", encoding="utf-8")
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo2:
        manifest_types.read_manifest(str(broken))
    assert str(broken) in str(excinfo2.value)