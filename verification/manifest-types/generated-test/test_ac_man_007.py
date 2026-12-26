# hotdocs-criterion: sha256:eed49788cedc1a31dbbc1aadd1a8187b78594f0b0ffcbd8871f3f6bba0c8859c
import hashlib
import json

import pytest

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UID = "entity.shop.orders"
DESCRIPTION = "Größe ✓"


def make_node():
    return manifest_types.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description=DESCRIPTION,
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
        original_file_path="models/orders.yml",
    )


def make_manifest(node):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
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

    # write_manifest twice into an existing directory
    node = make_node()
    manifest = make_manifest(node)
    existing = tmp_path / "existing"
    existing.mkdir()
    out = existing / "manifest.json"
    manifest_types.write_manifest(manifest, str(out))
    manifest_types.write_manifest(manifest, str(out))

    data = out.read_bytes()
    assert DESCRIPTION.encode("utf-8") in data
    assert b"\\u" not in data

    # node_checksum over canonical JSON without original_file_path
    d = manifest_types.manifest_to_dict(manifest)
    node_dict = dict(field(d, "nodes")[UID])
    node_dict.pop("original_file_path", None)
    canonical = json.dumps(
        node_dict, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    assert manifest_types.node_checksum(node) == expected

    # read_manifest errors carry the path
    missing = tmp_path / "nope.json"
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(missing))
    assert str(missing) in str(excinfo.value)

    bad = tmp_path / "bad.json"
    bad.write_text("{", encoding="utf-8")
    with pytest.raises(manifest_types.ManifestFormatError) as excinfo:
        manifest_types.read_manifest(str(bad))
    assert str(bad) in str(excinfo.value)