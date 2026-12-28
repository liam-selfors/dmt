# hotdocs-criterion: sha256:0785c199b7d4394d728c23419750eac28459ed6c8835651485f284fc8f8ea4cc
import dataclasses
import importlib.util
import sys
from pathlib import Path

import pytest

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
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
    return load_module(str(path), module_name)


_CACHE = {}


def _deps():
    if "mt" not in _CACHE:
        _CACHE["mt"] = _load_dep("manifest-types")
        _CACHE["dc"] = _load_dep("dialect-core")
    return _CACHE["mt"], _CACHE["dc"]


def _dialect_class():
    if "cls" in _CACHE:
        return _CACHE["cls"]
    _, dc = _deps()
    base_caps = dc.BaseDialect().capabilities
    caps = dataclasses.replace(base_caps, dialect="duckdb", not_valid=False)

    class NoNotValidDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = caps

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "duckdb"
            self.variant = None
            self.capabilities = caps

        def add_constraint(self, n, kind, k, m):
            return super().add_constraint(n, kind, k, m)

    _CACHE["cls"] = NoNotValidDialect
    return NoNotValidDialect


def _dialect():
    return _dialect_class()()


def _columns(catalog):
    mt, _ = _deps()
    cols = []
    for name in ("id", "parent_id"):
        kwargs = dict(name=name, type="integer", nullable=True, default=None)
        if catalog:
            kwargs["meta"] = {"physical_type": "INTEGER"}
        cols.append(mt.Column(**kwargs))
    return cols


def _manifest(defaults):
    mt, _ = _deps()
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=_columns(False),
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"]),
        checks=[mt.Check(name="ck_t", expression="id > 0")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_t",
                columns=["parent_id"],
                ref_unique_id="entity.shop.t",
                referenced_columns=["id"],
            )
        ],
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults=dict(defaults),
        nodes={"entity.shop.t": node},
    )


def _catalog(with_table):
    mt, _ = _deps()
    nodes = {}
    if with_table:
        nodes["table.core.t"] = mt.Node(
            unique_id="table.core.t",
            resource_type="table",
            package=None,
            name="t",
            database=None,
            schema="core",
            columns=_columns(True),
            original_file_path=None,
        )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={},
        nodes=nodes,
    )


def _constraint_name(step):
    sql = field(step, "sql")
    marker = "ADD CONSTRAINT "
    assert marker in sql, sql
    return sql.split(marker, 1)[1].split()[0]


DEFAULTS = [{}, {"constraint_validation": "deferred"}]


@pytest.mark.parametrize("defaults", DEFAULTS)
def test_existing_table_add_constraint_never_passes_not_valid(defaults):
    p = migration_planner.plan(_manifest(defaults), _catalog(True), _dialect())
    steps = field(p, "steps")
    add_steps = [s for s in steps if field(s, "kind") == "add_constraint"]
    names = [_constraint_name(s) for s in add_steps]
    assert names == ["pk_t", "ck_t", "fk_t"]
    for s in add_steps:
        assert "NOT VALID" not in field(s, "sql")


@pytest.mark.parametrize("defaults", DEFAULTS)
def test_empty_catalog_plan_raises_nothing(defaults):
    migration_planner.plan(_manifest(defaults), _catalog(False), _dialect())