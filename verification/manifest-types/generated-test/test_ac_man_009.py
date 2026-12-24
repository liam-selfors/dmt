# hotdocs-criterion: sha256:41c43309684bcbe3c36185d2a81e9a1094d2308a7b81f877452b0cbf80a4d364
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
        default="0",
        default_sql=False,
    )
    col_c = manifest_types.Column(
        name="c",
        type="decimal(10,2)",
        default="2.5",
        default_printed="('5'::numeric / (2)::numeric)",
    )
    node = manifest_types.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[col_a, col_b, col_c],
        original_file_path="models/t.yml",
    )
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def dict_columns(d):
    node = field(field(d, "nodes"), UID)
    return {field(c, "name"): c for c in field(node, "columns")}


def manifest_columns(m):
    node = field(m, "nodes")[UID]
    return {field(c, "name"): c for c in field(node, "columns")}


def contains_key(obj, key):
    if isinstance(obj, dict):
        if key in obj:
            return True
        return any(contains_key(v, key) for v in obj.values())
    if isinstance(obj, list):
        return any(contains_key(v, key) for v in obj)
    return False


def test_ac_man_009_default_sql_and_default_printed_round_trip():
    original = build_manifest()
    d = manifest_types.manifest_to_dict(original)
    # The dict must be plain JSON.
    json.dumps(d)

    cols = dict_columns(d)
    assert "default_sql" in cols["a"]
    assert cols["a"]["default_sql"] is True
    assert "default_sql" not in cols["b"]

    back = manifest_types.manifest_from_dict(copy.deepcopy(d))
    assert back == original

    # Checksum of the node with a.default_sql False equals that of a node
    # read from a dict with no default_sql key anywhere.
    unset = build_manifest(a_default_sql=False)
    unset_dict = manifest_types.manifest_to_dict(unset)
    assert not contains_key(unset_dict, "default_sql")

    stripped = copy.deepcopy(d)
    for c in field(field(field(stripped, "nodes"), UID), "columns"):
        c.pop("default_sql", None)
    assert not contains_key(stripped, "default_sql")
    from_stripped = manifest_types.manifest_from_dict(stripped)
    node_from_stripped = field(from_stripped, "nodes")[UID]
    unset_node = field(unset, "nodes")[UID]
    assert manifest_types.node_checksum(unset_node) == manifest_types.node_checksum(
        node_from_stripped
    )

    # Removing column a's default_sql key reads back as false.
    no_key = copy.deepcopy(d)
    del dict_columns(no_key)["a"]["default_sql"]
    read_no_key = manifest_types.manifest_from_dict(no_key)
    assert field(manifest_columns(read_no_key)["a"], "default_sql") is False

    # default_printed round-trips, is omitted when None, and reads None when absent.
    assert cols["c"]["default_printed"] == "('5'::numeric / (2)::numeric)"
    assert field(manifest_columns(back)["c"], "default_printed") == (
        "('5'::numeric / (2)::numeric)"
    )
    assert "default_printed" not in cols["b"]
    assert "default_printed" not in cols["a"]
    assert field(manifest_columns(back)["b"], "default_printed") is None

    no_printed = copy.deepcopy(d)
    del dict_columns(no_printed)["c"]["default_printed"]
    read_no_printed = manifest_types.manifest_from_dict(no_printed)
    assert field(manifest_columns(read_no_printed)["c"], "default_printed") is None