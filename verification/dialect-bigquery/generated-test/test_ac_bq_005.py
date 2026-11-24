# hotdocs-criterion: sha256:9c43ac2cd2deddf644286bcbe4665f1e1bc5c708b0ecc3ceea3c988ab0c05819
import importlib.util
import sys
from pathlib import Path

import dialect_bigquery


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_bigquery.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    path = base / "manifest_types.py"
    if not path.is_file():
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _node(mt, bigquery_options):
    return mt.Node(
        unique_id="entity.shop.events",
        resource_type="entity",
        package="shop",
        name="events",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="k", type="integer", nullable=True),
            mt.Column(name="d", type="date", nullable=True),
        ],
        primary_key=None,
        physical={"bigquery": bigquery_options},
        original_file_path="models/events.yml",
    )


def _render(d, node):
    stmts = d.create_table(node, {})
    assert isinstance(stmts, list) and stmts
    create = next(s for s in stmts if s.startswith("CREATE TABLE"))
    return create, "\n".join(stmts)


def test_ac_bq_005_physical_options_render_and_validate():
    mt = _manifest_types()
    d = dialect_bigquery.dialect()

    first_opts = {
        "partition_by": {"field": "k", "range": {"start": 0, "end": 100, "interval": 10}},
        "labels": {"team": "fin"},
    }
    second_opts = {"partition_by": {"field": "d"}}
    invalid_opts = {
        "partition_by": {"field": "d", "granularity": "week"},
        "cluster_by": ["a", "b", "c", "d", "e"],
        "colour": 1,
    }

    assert list(d.validate_physical(first_opts)) == []
    assert list(d.validate_physical(second_opts)) == []

    create1, _ = _render(d, _node(mt, first_opts))
    assert " PARTITION BY RANGE_BUCKET(k, GENERATE_ARRAY(0, 100, 10))" in create1
    assert 'labels=[("team", "fin")]' in create1

    create2, _ = _render(d, _node(mt, second_opts))
    assert " PARTITION BY d" in create2
    assert "TRUNC" not in create2

    messages = list(d.validate_physical(invalid_opts))
    assert len(messages) == 3, messages
    assert any("granularity" in m for m in messages), messages
    assert any("cluster_by" in m for m in messages), messages
    assert any("colour" in m for m in messages), messages
    assert "unknown physical option colour" in messages
    for name in ("granularity", "cluster_by", "colour"):
        assert sum(1 for m in messages if name in m) >= 1
    # each message names a distinct problem
    gran = [m for m in messages if "granularity" in m]
    clus = [m for m in messages if "cluster_by" in m]
    col = [m for m in messages if "colour" in m]
    assert set(gran).isdisjoint(col)
    assert set(clus).isdisjoint(col)
    assert set(gran).isdisjoint(clus)