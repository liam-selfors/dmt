# hotdocs-criterion: sha256:3a4bd86fdb1a31ff63f0536687485e3e157c0fb2c7f0205db9db86b5edb6ebc3
import copy
import json

import manifest_types


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UID = "entity.shop.t"


def build_manifest(a_default_sql=True):
    col_a = manifest_types.Column(
        name="a",
        type="uuid",
        nullable=False,
        default="gen_random_uuid()",
        default_sql=a_default_sql,
    )
    col_b = manifest_types.Column(
        name="b",
        type="integer",
        nullable=True,
        default="0",
        default_sql=False,
    )
    node = manifest_types.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[col_a, col_b],
        original_file_path="models/t.yml",
    )
    metadata = manifest_types.new_metadata()
    return manifest_types.Manifest(
        metadata=metadata,
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def find_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return True
        return any(find_key(v, key) for v in obj.values())
    if isinstance(obj, list):
        return any(find_key(v, key) for v in obj)
    return False


def strip_key(obj, key):
    if isinstance(obj, dict):
        obj.pop(key, None)
        for v in obj.values():
            strip_key(v, key)
    elif isinstance(obj, list):
        for v in obj:
            strip_key(v, key)
    return obj


def column_by_name(columns, name):
    for c in columns:
        if field(c, "name") == name:
            return c
    raise AssertionError("column " + repr(name) + " not found")


def test_ac_man_009_default_sql_round_trip_and_checksum():
    original = build_manifest(a_default_sql=True)
    d = manifest_types.manifest_to_dict(original)
    # Must be plain JSON-serializable
    d = json.loads(json.dumps(d))

    cols = d["nodes"][UID]["columns"]
    a = column_by_name(cols, "a")
    b = column_by_name(cols, "b")
    assert "default_sql" in a
    assert a["default_sql"] is True
    assert "default_sql" not in b

    back = manifest_types.manifest_from_dict(copy.deepcopy(d))
    assert back == original

    # Same node with column a's default_sql set to false
    flipped = build_manifest(a_default_sql=False)
    flipped_node = field(field(flipped, "nodes"), UID)
    checksum_flipped = manifest_types.node_checksum(flipped_node)

    flipped_dict = json.loads(json.dumps(manifest_types.manifest_to_dict(flipped)))
    assert not find_key(flipped_dict, "default_sql")

    # Checksum computed from a dict with no default_sql key anywhere
    stripped = strip_key(copy.deepcopy(d), "default_sql")
    assert not find_key(stripped, "default_sql")
    from_stripped = manifest_types.manifest_from_dict(stripped)
    stripped_node = field(field(from_stripped, "nodes"), UID)
    checksum_stripped = manifest_types.node_checksum(stripped_node)
    assert checksum_flipped == checksum_stripped

    # Reading the dict with column a's default_sql key removed gives false
    removed = copy.deepcopy(d)
    del column_by_name(removed["nodes"][UID]["columns"], "a")["default_sql"]
    read = manifest_types.manifest_from_dict(removed)
    read_node = field(field(read, "nodes"), UID)
    read_a = column_by_name(field(read_node, "columns"), "a")
    assert field(read_a, "default_sql") is False
    read_b = column_by_name(field(read_node, "columns"), "b")
    assert field(read_b, "default_sql") is False