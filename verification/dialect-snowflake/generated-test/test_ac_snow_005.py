# hotdocs-criterion: sha256:f2ee05056b24877ef9878d78fe8888764b1d5be4a61c45c6bb4c3fa9e31510b1
import importlib.util
import os
import sys
from pathlib import Path

import dialect_snowflake


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node(mt, physical):
    return mt.Node(
        unique_id="entity.core.t",
        resource_type="entity",
        package="core",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[mt.Column(name="id", type="bigint")],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical=physical,
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def test_ac_snow_005_physical_options_render_and_validate():
    mt = _manifest_types()
    d = dialect_snowflake.dialect()

    node = _node(
        mt,
        {
            "snowflake": {
                "transient": True,
                "cluster_by": ["id"],
                "data_retention_time_in_days": 1,
                "change_tracking": True,
            }
        },
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="core",
        target_name="dev",
        adapter_type="snowflake",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.core.t": node},
    )
    d.bind(manifest)

    statements = d.create_table(node, {})
    assert isinstance(statements, list)
    assert statements
    stmt = statements[0]
    assert stmt.startswith("CREATE TRANSIENT TABLE core.t ("), stmt
    assert stmt.endswith(
        ") CLUSTER BY (id) DATA_RETENTION_TIME_IN_DAYS = 1 CHANGE_TRACKING = TRUE"
    ), stmt

    messages = d.validate_physical(
        {
            "cluster_by": [],
            "data_retention_time_in_days": 91,
            "transient": "y",
            "zorder": 1,
        }
    )
    messages = list(messages)
    assert len(messages) == 4, messages
    for key in ("cluster_by", "data_retention_time_in_days", "transient", "zorder"):
        matching = [m for m in messages if key in str(m)]
        assert len(matching) == 1, (key, messages)