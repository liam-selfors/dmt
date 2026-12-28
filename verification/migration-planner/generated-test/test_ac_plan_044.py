# hotdocs-criterion: sha256:84b6ffbee4eb995ba5b0f656d46a45118fdd1f49ae5bb849b93eb6931f1a3670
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


def _candidate_gen_dirs():
    here = Path(migration_planner.__file__).resolve()
    out = []
    for p in here.parents:
        if p.name == "gen" and p not in out:
            out.append(p)
    for p in here.parents:
        g = p / "gen"
        if g.is_dir() and g not in out:
            out.append(g)
    return out


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("dependency " + slug + " not found")


def _dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _dialects(dc):
    class DuckNamed(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "duckdb"
            self.variant = None
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="duckdb", indexes=True
            )

    class Pg(dc.BaseDialect):
        name = "postgres"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "postgres"
            self.variant = None
            self.capabilities = dataclasses.replace(
                self.capabilities, dialect="postgres", indexes=True
            )

        def fold_identifier(self, name):
            return name.lower()

        def create_extension(self, name, schema):
            return [
                "CREATE EXTENSION IF NOT EXISTS "
                + name
                + (" SCHEMA " + schema if schema else "")
            ]

        def create_index(self, n, i):
            pg = field(i, "postgres")
            opclasses = []
            if pg:
                opclasses = list(field(pg, "opclass") or [])
            cols = []
            for pos, col in enumerate(field(i, "columns")):
                text = self.quote_identifier(col)
                if pos < len(opclasses) and opclasses[pos]:
                    text = text + " " + opclasses[pos]
                cols.append(text)
            unique = "UNIQUE " if field(i, "unique") else ""
            return [
                "CREATE "
                + unique
                + "INDEX "
                + self.quote_identifier(field(i, "name"))
                + " ON "
                + self.relation(n)
                + " ("
                + ", ".join(cols)
                + ")"
            ]

    return DuckNamed, Pg


def build_manifest(mt, adapter_type):
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="label", type="string"),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="native"),
        indexes=[
            mt.Index(
                name="ix_l",
                columns=["label"],
                unique=False,
                postgres={"method": "gin", "opclass": ["gin_trgm_ops"]},
            )
        ],
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


def build_catalog(mt, adapter_type):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
        platform={"views": [{"schema": "core", "name": "v", "kind": "view"}]},
    )


def index_sqls(p):
    out = []
    for step in field(p, "steps"):
        sql = field(step, "sql")
        if "INDEX" in sql.upper() and "ix_l" in sql:
            out.append(sql)
    return out


def test_ac_plan_044_opclass_kept_as_written_without_postgres_platform():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    DuckNamed, Pg = _dialects(dc)

    # duckdb: no PlanError, postgres options not used, warning given
    try:
        p = migration_planner.plan(
            build_manifest(mt, "duckdb"), build_catalog(mt, "duckdb"), DuckNamed()
        )
    except migration_planner.PlanError as e:  # pragma: no cover
        pytest.fail("unexpected PlanError on duckdb: " + str(e))

    sqls = index_sqls(p)
    assert len(sqls) == 1, sqls
    assert "gin" not in sqls[0].lower()
    assert "gin_trgm_ops" not in sqls[0]
    assert (
        "index ix_l of core.t: its postgres options are not used on duckdb"
        in list(field(p, "warnings"))
    )

    # Pg with the same catalog: no resolution, opclass stays as written
    try:
        p2 = migration_planner.plan(
            build_manifest(mt, "postgres"), build_catalog(mt, "postgres"), Pg()
        )
    except migration_planner.PlanError as e:  # pragma: no cover
        pytest.fail("unexpected PlanError on postgres: " + str(e))

    sqls2 = index_sqls(p2)
    assert len(sqls2) == 1, sqls2
    assert "(label gin_trgm_ops)" in sqls2[0]