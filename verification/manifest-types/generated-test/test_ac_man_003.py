# hotdocs-criterion: sha256:0edd2a0e8485d1e2ac5c559da83ead679108da805e918b2ebbc4447da448ff6d
import manifest_types

import os


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_node(name):
    col = manifest_types.Column(name="id", type="bigint", nullable=False)
    return manifest_types.Node(
        unique_id="entity.p." + name,
        resource_type="entity",
        package="p",
        name=name,
        schema="core",
        columns=[col],
        original_file_path="models/" + name + ".yml",
    )


def _make_manifest():
    nodes = {}
    nodes["entity.p.b"] = _make_node("b")
    nodes["entity.p.a"] = _make_node("a")
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="p",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_man_003_write_read_roundtrip_deterministic(tmp_path):
    m = _make_manifest()
    path1 = tmp_path / "x" / "manifest.json"
    path2 = tmp_path / "y" / "z" / "manifest.json"
    assert not path1.parent.exists()
    assert not path2.parent.exists()

    manifest_types.write_manifest(m, str(path1))
    manifest_types.write_manifest(m, str(path2))

    assert path1.is_file()
    assert path2.is_file()

    data1 = path1.read_bytes()
    data2 = path2.read_bytes()
    assert data1 == data2
    assert data1.endswith(b"\n")

    text = data1.decode("utf-8")
    pos_a = text.find('"entity.p.a"')
    pos_b = text.find('"entity.p.b"')
    assert pos_a != -1
    assert pos_b != -1
    assert pos_a < pos_b

    back = manifest_types.read_manifest(str(path1))
    assert back == m
    back_nodes = field(back, "nodes")
    assert set(back_nodes.keys()) == {"entity.p.a", "entity.p.b"}


def test_ac_man_003_read_missing_path_raises(tmp_path):
    missing = tmp_path / "nope" / "manifest.json"
    assert not os.path.exists(str(missing))
    raised = None
    try:
        manifest_types.read_manifest(str(missing))
    except manifest_types.ManifestFormatError as exc:
        raised = exc
    assert raised is not None
    assert isinstance(raised, ValueError)
    assert "manifest.json" in str(raised)