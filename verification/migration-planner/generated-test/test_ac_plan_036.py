# hotdocs-criterion: sha256:b2238abaab160caf123356677bf7ec141f1970e2031e0640c11a9e29b5c69d45
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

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
    candidates = []
    for p in Path(migration_planner.__file__).resolve().parents:
        if p.name == "gen":
            candidates.append(p)
    for p in [Path.cwd().resolve()] + list(Path.cwd().resolve().parents):
        if p.name == "gen":
            candidates.append(p)
        if (p / "gen").is_dir():
            candidates.append(p / "gen")
    for c in candidates:
        if c.is_dir():
            return c
    return Path.cwd() / "gen"


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


SUFFIX = " (declared in dmt_project.yml, so created whatever --select selects)"
UID = "entity.shop.t"

DECLARED_EXTENSIONS = [
    {"name": "pg_trgm", "schema": "ext"},
    {"name": "citext", "schema": None},
    {"name": "btree_gin", "schema": "a"},
]


def _deps():
    manifest_types = _load_dependency("manifest-types")
    dialect_core = _load_dependency("dialect-core")
    return manifest_types, dialect_core


def _base_caps(BaseDialect):
    caps = getattr(BaseDialect, "capabilities", None)
    if caps is None or not dataclasses.is_dataclass(caps):
        caps = BaseDialect().capabilities
    return caps


def _make_pg(dialect_core):
    BaseDialect = dialect_core.BaseDialect
    caps = dataclasses.replace(_base_caps(BaseDialect), dialect="postgres", indexes=True)

    class Pg(BaseDialect):
        name = "postgres"
        variant = None
        capabilities = caps

        def fold_identifier(self, name):
            return name.lower()

        def create_extension(self, name, schema):
            return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]

        def create_index(self, n, i):
            pg = field(i, "postgres")
            opclasses = []
            if pg:
                opclasses = list(field(pg, "opclass") or [])
            cols = []
            for pos, col in enumerate(field(i, "columns")):
                text = self.quote_identifier(col)
                if pos < len(opclasses) and opclasses[pos]:
                    text += " " + opclasses[pos]
                cols.append(text)
            unique = "UNIQUE " if field(i, "unique") else ""
            return [
                "CREATE " + unique + "INDEX " + self.quote_identifier(field(i, "name"))
                + " ON " + self.relation(n) + " (" + ", ".join(cols) + ")"
            ]

    return Pg


def _make_duck(dialect_core):
    BaseDialect = dialect_core.BaseDialect
    caps = dataclasses.replace(_base_caps(BaseDialect), dialect="duckdb")

    class Duck(BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = caps

    return Duck


def _entity(manifest_types, indexes=None):
    return manifest_types.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            manifest_types.Column(name="id", type="integer"),
            manifest_types.Column(name="label", type="string"),
        ],
        primary_key=None,
        indexes=list(indexes or []),
        original_file_path="models/t.yml",
    )


def _manifest(manifest_types, adapter_type, node):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
        api=None,
        platform={"postgres": {"extensions": [dict(e) for e in DECLARED_EXTENSIONS]}},
    )


def _catalog(manifest_types, adapter_type, platform):
    return manifest_types.Manifest(
        metadata=manifest_types.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
        api=None,
        platform=platform,
    )


def _pg_catalog(manifest_types):
    return _catalog(
        manifest_types,
        "postgres",
        {
            "postgres": {
                "extensions": [
                    {"name": "citext", "schema": "public"},
                    {"name": "btree_gin", "schema": "public"},
                ],
                "opclasses": [],
            }
        },
    )


def _check_extension_steps(Pg, steps, description):
    dialect = Pg()
    assert len(steps) >= 2
    first, second = steps[0], steps[1]
    for s in (first, second):
        assert field(s, "kind") == "create_extension"
        assert field(s, "classification") == "additive"
        assert field(s, "unique_id") is None
        assert field(s, "relation_key") is None
        assert field(s, "description") == description
    assert field(first, "sql") == dialect.create_schema("ext")[0]
    assert field(second, "sql") == "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"
    kinds = [field(s, "kind") for s in steps]
    assert "create_schema" in kinds
    assert kinds.index("create_schema") > 1
    for s in steps:
        sql = field(s, "sql")
        assert "CREATE EXTENSION IF NOT EXISTS citext" not in sql
        assert "CREATE EXTENSION IF NOT EXISTS btree_gin" not in sql
    ext_steps = [s for s in steps if field(s, "kind") == "create_extension"]
    assert len(ext_steps) == 2


def test_ac_plan_036_postgres_extensions():
    manifest_types, dialect_core = _deps()
    Pg = _make_pg(dialect_core)

    manifest = _manifest(manifest_types, "postgres", _entity(manifest_types))
    p = migration_planner.plan(manifest, _pg_catalog(manifest_types), Pg())
    steps = list(field(p, "steps"))
    _check_extension_steps(Pg, steps, "create extension pg_trgm in schema ext")
    assert "extension btree_gin is installed in schema public, not a; dmt doesn't move it" in list(
        field(p, "warnings")
    )

    manifest2 = _manifest(manifest_types, "postgres", _entity(manifest_types))
    p2 = migration_planner.plan(manifest2, _pg_catalog(manifest_types), Pg(), select=[UID])
    steps2 = list(field(p2, "steps"))
    _check_extension_steps(Pg, steps2, "create extension pg_trgm in schema ext" + SUFFIX)
    assert field(steps2[0], "description").endswith(SUFFIX)
    assert field(steps2[1], "description").endswith(SUFFIX)


def test_ac_plan_036_duckdb_ignores_postgres_options():
    manifest_types, dialect_core = _deps()
    Duck = _make_duck(dialect_core)

    index = manifest_types.Index(
        name="ix_l",
        columns=["label"],
        unique=False,
        postgres={"method": "gin", "opclass": [None]},
    )
    manifest = _manifest(manifest_types, "duckdb", _entity(manifest_types, [index]))
    catalog = _catalog(manifest_types, "duckdb", None)
    p = migration_planner.plan(manifest, catalog, Duck())
    steps = list(field(p, "steps"))
    assert not [s for s in steps if field(s, "kind") == "create_extension"]
    index_sqls = [
        field(s, "sql") for s in steps
        if "INDEX" in field(s, "sql") and "ix_l" in field(s, "sql")
    ]
    assert index_sqls
    for sql in index_sqls:
        assert "USING" not in sql.upper()
    warnings = list(field(p, "warnings"))
    assert "extensions in dmt_project.yml are used only on PostgreSQL" in warnings
    assert "index ix_l of core.t: its postgres options are not used on duckdb" in warnings