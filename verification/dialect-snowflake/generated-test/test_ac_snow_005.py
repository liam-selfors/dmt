# hotdocs-criterion: sha256:2907ab041304c1667b7319bbb20d4ff55cc59a3734f579ad9a70c2738d9001bc
import importlib.util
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


def _gen_dir():
    return next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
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


def _node():
    mt = _manifest_types()
    column = mt.Column(name="id", type="bigint")
    return mt.Node(
        unique_id="entity.core.t",
        resource_type="entity",
        package="core",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[column],
        primary_key=None,
        physical={
            "snowflake": {
                "transient": True,
                "cluster_by": ["id"],
                "data_retention_time_in_days": 1,
                "change_tracking": True,
            }
        },
        original_file_path="models/t.yml",
    )


def test_ac_snow_005_physical_options_render_and_validate():
    d = dialect_snowflake.dialect()
    node = _node()

    statements = d.create_table(node, {})
    assert isinstance(statements, list)
    creates = [s for s in statements if s.startswith("CREATE")]
    assert creates, statements
    stmt = creates[0]
    assert stmt.startswith("CREATE TRANSIENT TABLE core.t ("), stmt
    assert stmt.endswith(
        ") CLUSTER BY (id) DATA_RETENTION_TIME_IN_DAYS = 1 CHANGE_TRACKING = TRUE"
    ), stmt

    options = {
        "cluster_by": [],
        "data_retention_time_in_days": 91,
        "transient": "y",
        "zorder": 1,
    }
    messages = d.validate_physical(options)
    messages = list(messages)
    assert len(messages) == 4, messages

    keys = ["cluster_by", "data_retention_time_in_days", "transient", "zorder"]
    for key in keys:
        assert any(key in m for m in messages), (key, messages)
    # each message names a distinct option
    named = set()
    for m in messages:
        hits = [k for k in keys if k in m]
        assert len(hits) == 1, (m, hits)
        named.add(hits[0])
    assert named == set(keys)