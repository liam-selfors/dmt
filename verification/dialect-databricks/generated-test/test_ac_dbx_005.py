# hotdocs-criterion: sha256:af78c5fa00eb526ac0806b8865b99e98e577c268076402767ccf489ec6cd172e
import importlib.util
import os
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
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


class _Modes(dict):
    """An empty constraint-mode mapping, also readable as a ResolvedEnforcement."""

    def __init__(self):
        super().__init__()
        self.modes = {}
        self.kinds = {}
        self.errors = []


def _messages(result):
    return [str(m) for m in list(result)]


def test_ac_dbx_005_validate_physical_and_create_table():
    d = dialect_databricks.dialect()

    combined = _messages(
        d.validate_physical({"partitioned_by": ["d"], "cluster_by": ["d"]})
    )
    assert any(
        "partitioned_by and cluster_by cannot be combined" in m for m in combined
    ), combined

    bad_props = _messages(d.validate_physical({"table_properties": {"a": 1}}))
    assert any(m.startswith("table_properties must be") for m in bad_props), bad_props

    unknown = _messages(d.validate_physical({"zorder": ["x"]}))
    assert "unknown physical option zorder" in unknown, unknown

    options = {"partitioned_by": ["d"], "column_mapping": False, "location": "s3://b/p"}
    assert _messages(d.validate_physical(dict(options))) == []

    mt = _manifest_types()
    node = mt.Node(
        unique_id="entity.shop.events",
        resource_type="entity",
        package="shop",
        name="events",
        database=None,
        schema="core",
        description="",
        columns=[mt.Column(name="d", type="date", nullable=True, description="")],
        physical={"databricks": dict(options)},
        original_file_path="models/events.yml",
    )

    statements = list(d.create_table(node, _Modes()))
    assert statements, statements
    create = statements[0]
    assert create.startswith("CREATE TABLE"), create
    assert create.endswith(
        ") USING DELTA PARTITIONED BY (d) LOCATION 's3://b/p'"
    ), create
    for stmt in statements:
        assert "TBLPROPERTIES" not in stmt, statements