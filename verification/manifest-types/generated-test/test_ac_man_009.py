# hotdocs-criterion: sha256:47fbd6a69bc8d8c1b18f6095113de43b58b5d0fc7301ee1910cd6f6be5cb9b35
import copy

import manifest_types


UID = "entity.shop.t"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_column(name, type_, default=None, default_sql=False, default_printed=None):
    return manifest_types.Column(
        name=name,
        type=type_,
        nullable=True,
        default=default,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
        default_sql=default_sql,
        default_printed=default_printed,
    )


def make_node(columns):
    return manifest_types.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def make_manifest(node):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
    )


def build_columns(a_default_sql=True):
    return [
        make_column("a", "uuid", default="gen_random_uuid()", default_sql=a_default_sql),
        make_column("b", "integer", default="0", default_sql=False),
        make_column(
            "c",
            "decimal(10,2)",
            default="2.5",
            default_sql=False,
            default_printed="('5'::numeric / (2)::numeric)",
        ),
    ]


def dict_columns(d):
    return {c["name"]: c for c in d["nodes"][UID]["columns"]}


def manifest_columns(m):
    node = field(m, "nodes")[UID]
    return {field(c, "name"): c for c in field(node, "columns")}


def has_key_anywhere(value, key):
    if isinstance(value, dict):
        if key in value:
            return True
        return any(has_key_anywhere(v, key) for v in value.values())
    if isinstance(value, list):
        return any(has_key_anywhere(v, key) for v in value)
    return False


def remove_key_everywhere(value, key):
    if isinstance(value, dict):
        value.pop(key, None)
        for v in value.values():
            remove_key_everywhere(v, key)
    elif isinstance(value, list):
        for v in value:
            remove_key_everywhere(v, key)


def test_ac_man_009_default_sql_and_default_printed_round_trip():
    original = make_manifest(make_node(build_columns(a_default_sql=True)))

    d = manifest_types.manifest_to_dict(original)
    cols = dict_columns(d)

    # Column a carries default_sql true; column b has no default_sql key.
    assert cols["a"]["default_sql"] is True
    assert "default_sql" not in cols["b"]

    # Round trip equals the original.
    back = manifest_types.manifest_from_dict(copy.deepcopy(d))
    assert back == original
    back_cols = manifest_columns(back)
    assert field(back_cols["a"], "default_sql") is True
    assert field(back_cols["b"], "default_sql") is False

    # node_checksum of the node with a.default_sql false equals the checksum
    # computed from a dict with no default_sql key anywhere.
    node_false = make_node(build_columns(a_default_sql=False))
    m_false = make_manifest(copy.deepcopy(node_false))
    d_false = manifest_types.manifest_to_dict(m_false)
    assert not has_key_anywhere(d_false["nodes"], "default_sql")

    d_stripped = copy.deepcopy(d)
    remove_key_everywhere(d_stripped["nodes"], "default_sql")
    assert not has_key_anywhere(d_stripped, "default_sql")
    from_stripped = manifest_types.manifest_from_dict(copy.deepcopy(d_stripped))
    stripped_node = field(from_stripped, "nodes")[UID]
    assert manifest_types.node_checksum(node_false) == manifest_types.node_checksum(
        stripped_node
    )

    # Removing column a's default_sql key reads back as false.
    d_no_a = copy.deepcopy(d)
    for c in d_no_a["nodes"][UID]["columns"]:
        if c["name"] == "a":
            del c["default_sql"]
    read_no_a = manifest_types.manifest_from_dict(d_no_a)
    assert field(manifest_columns(read_no_a)["a"], "default_sql") is False

    # default_printed: c round-trips; b has no key; absent key reads None.
    assert cols["c"]["default_printed"] == "('5'::numeric / (2)::numeric)"
    assert field(back_cols["c"], "default_printed") == "('5'::numeric / (2)::numeric)"
    assert "default_printed" not in cols["b"]
    assert "default_printed" not in cols["a"]
    assert field(back_cols["b"], "default_printed") is None

    d_no_printed = copy.deepcopy(d)
    for c in d_no_printed["nodes"][UID]["columns"]:
        if c["name"] == "c":
            del c["default_printed"]
    read_no_printed = manifest_types.manifest_from_dict(d_no_printed)
    assert field(manifest_columns(read_no_printed)["c"], "default_printed") is None