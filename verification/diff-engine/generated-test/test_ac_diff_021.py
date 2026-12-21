# hotdocs-criterion: sha256:1b1c500a47f4dd4c4f7ee368d5fd07e912aa9bae70aa964c15a6e56bf1e5075d
import importlib.util
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, module_name)


def _metadata(mt):
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _entity(mt, unique_id, name, physical, renamed_from=None):
    return mt.Node(
        unique_id=unique_id,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="amount", type="decimal(10,2)", nullable=True),
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical=physical,
        grants=[],
        renamed_from=renamed_from,
        original_file_path="models/orders.yml",
    )


def _manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=_metadata(mt),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def test_ac_diff_021_renamed_entity_with_changed_physical_options_is_renamed_then_rebuilt():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")

    dialect = dc.BaseDialect()
    key = dialect.variant if getattr(dialect, "variant", None) else dialect.name

    desired_physical = {key: {"cluster_by": ["id"]}}
    previous_physical = {key: {"cluster_by": ["amount"]}}

    desired = _entity(mt, "entity.shop.orders", "orders", desired_physical, renamed_from="was_orders")
    manifest = _manifest(mt, [desired])

    # The previous manifest holds the entity as it was last applied (named was_orders),
    # reachable both by the entity's unique id and by its former name.
    prev_by_id = _entity(mt, "entity.shop.orders", "was_orders", previous_physical)
    prev_by_old_name = _entity(mt, "entity.shop.was_orders", "was_orders", previous_physical)
    previous = _manifest(mt, [prev_by_id, prev_by_old_name])

    catalog_table = mt.Node(
        unique_id="table.core.was_orders",
        resource_type="table",
        package=None,
        name="was_orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(name="id", type="bigint", nullable=False,
                      meta={"physical_type": "BIGINT"}),
            mt.Column(name="amount", type="decimal(10,2)", nullable=True,
                      meta={"physical_type": "DECIMAL(10,2)"}),
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )
    catalog = _manifest(mt, [catalog_table], project_name=None)

    modes = {"entity.shop.orders": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)

    changes = list(field(result, "changes"))
    summary = [(field(c, "kind"), field(c, "detail")) for c in changes]
    assert len(changes) == 2, summary

    first, second = changes
    assert field(first, "kind") == "rename_table", summary
    assert dict(field(first, "detail")) == {"from": "was_orders", "to": "orders"}, summary

    assert field(second, "kind") == "rebuild_table", summary
    assert dict(field(second, "detail")) == {"reason": "physical options changed"}, summary

    assert list(field(result, "unmanaged")) == []