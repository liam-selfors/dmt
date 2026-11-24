# hotdocs-criterion: sha256:4f5c7be922f740652a217bd08550926a24d7b752d2adf22f72204851d8443654
import importlib.util
import sys
from pathlib import Path

import dialect_databricks


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_databricks.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _messages(result):
    return [str(m) for m in result]


def test_invalid_partitioned_and_clustered_combination():
    d = dialect_databricks.dialect()
    msgs = _messages(d.validate_physical({"partitioned_by": ["d"], "cluster_by": ["d"]}))
    assert any("partitioned_by and cluster_by cannot be combined" in m for m in msgs), msgs


def test_invalid_table_properties_value():
    d = dialect_databricks.dialect()
    msgs = _messages(d.validate_physical({"table_properties": {"a": 1}}))
    assert msgs, msgs
    assert any("table_properties" in m and "must be" in m for m in msgs), msgs


def test_unknown_zorder_option():
    d = dialect_databricks.dialect()
    msgs = _messages(d.validate_physical({"zorder": ["x"]}))
    assert any("unknown physical option zorder" in m for m in msgs), msgs


def test_valid_node_validates_and_renders_without_tblproperties():
    mt = _manifest_types()
    options = {"partitioned_by": ["d"], "column_mapping": False, "location": "s3://b/p"}
    d = dialect_databricks.dialect()
    assert _messages(d.validate_physical(options)) == []

    column = mt.Column(name="d", type="date", nullable=True)
    node = mt.Node(
        unique_id="entity.shop.events",
        resource_type="entity",
        package="shop",
        name="events",
        database=None,
        schema="core",
        columns=[column],
        physical={"databricks": dict(options)},
        original_file_path="models/events.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="databricks",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.events": node},
    )
    d.bind(manifest)
    statements = d.create_table(node, {})
    assert statements, statements
    create = statements[0]
    assert create.startswith("CREATE TABLE"), create
    assert create.endswith(") USING DELTA PARTITIONED BY (d) LOCATION 's3://b/p'"), create
    for stmt in statements:
        assert "TBLPROPERTIES" not in stmt, stmt