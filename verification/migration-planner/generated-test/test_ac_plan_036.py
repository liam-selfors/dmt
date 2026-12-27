# hotdocs-criterion: sha256:88f82800a49d86329a705739f43b4060a24f8e4f436d44802e4edb1fc13b1e64
import importlib.util
import sys
from pathlib import Path

import pytest

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dirs():
    out = []
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen" and p not in out:
            out.append(p)
        cand = p / "gen"
        if cand.is_dir() and cand not in out:
            out.append(cand)
    return out


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(flat, module_name)
        if pkg.is_file():
            return load_module(pkg, module_name)
    raise RuntimeError("cannot locate dependency " + slug)


_DEPS = {}


def _deps():
    if not _DEPS:
        _DEPS["mt"] = _load_dep("manifest-types")
        _DEPS["dc"] = _load_dep("dialect-core")
    return _DEPS["mt"], _DEPS["dc"]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


DECLARED = [
    {"name": "pg_trgm", "schema": "ext"},
    {"name": "citext", "schema": None},
    {"name": "btree_gin", "schema": "a"},
]

_CLASSES = {}


def _dialect_classes():
    if not _CLASSES:
        _, dc = _deps()

        class Pg(dc.BaseDialect):
            name = "postgres"

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.name = "postgres"
                if not getattr(self.capabilities, "indexes", True):
                    self.capabilities.indexes = True

            def create_extension(self, name, schema):
                return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]

        class Duck(dc.BaseDialect):
            name = "duckdb"

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.name = "duckdb"

        _CLASSES["pg"] = Pg
        _CLASSES["duck"] = Duck
    return _CLASSES["pg"], _CLASSES["duck"]


def _entity(indexes=None):
    mt, _ = _deps()
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        primary_key=None,
        indexes=list(indexes or []),
        original_file_path="models/t.yml",
    )


def _manifest(adapter, indexes=None):
    mt, _ = _deps()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type=adapter,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": _entity(indexes)},
        api=None,
        platform={"postgres": {"extensions": [dict(e) for e in DECLARED]}},
    )


def _catalog(adapter):
    mt, _ = _deps()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type=adapter,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
        api=None,
        platform={
            "postgres": {
                "extensions": [
                    {"name": "citext", "schema": "public"},
                    {"name": "btree_gin", "schema": "public"},
                ],
                "opclasses": [],
            }
        },
    )


def _sql_list(step):
    sql = field(step, "sql")
    if isinstance(sql, (list, tuple)):
        return list(sql)
    return [sql]


def _all_sql(p):
    out = []
    for s in field(p, "steps"):
        out.extend(_sql_list(s))
    return out


def _check_first_extension_group(p, expected_description):
    Pg, _ = _dialect_classes()
    steps = list(field(p, "steps"))
    assert steps, "plan has no steps"
    assert field(steps[0], "kind") == "create_extension"
    ext_run = []
    for s in steps:
        if field(s, "kind") != "create_extension":
            break
        ext_run.append(s)
    for s in ext_run:
        assert field(s, "unique_id") is None
        assert field(s, "relation_key") is None
        assert field(s, "classification") == "additive"
        assert field(s, "description") == expected_description
    sql = []
    for s in ext_run:
        sql.extend(_sql_list(s))
    expected = list(Pg().create_schema("ext")) + ["CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"]
    assert sql == expected
    kinds = [field(s, "kind") for s in steps]
    assert "create_schema" in kinds
    assert kinds.index("create_schema") >= len(ext_run)
    assert kinds.count("create_extension") == len(ext_run)
    for s in steps:
        if field(s, "kind") == "create_extension":
            desc = field(s, "description")
            assert "citext" not in desc and "btree_gin" not in desc
    for q in _all_sql(p):
        assert "EXTENSION IF NOT EXISTS citext" not in q
        assert "EXTENSION IF NOT EXISTS btree_gin" not in q
    return steps


def test_postgres_extensions_planned_first():
    Pg, _ = _dialect_classes()
    p = migration_planner.plan(_manifest("postgres"), _catalog("postgres"), Pg())
    _check_first_extension_group(p, "create extension pg_trgm in schema ext")
    warnings = list(field(p, "warnings"))
    assert "extension btree_gin is installed in schema public, not a; dmt doesn't move it" in warnings


def test_postgres_extensions_with_select():
    Pg, _ = _dialect_classes()
    p = migration_planner.plan(
        _manifest("postgres"), _catalog("postgres"), Pg(), select=["entity.shop.t"]
    )
    _check_first_extension_group(
        p,
        "create extension pg_trgm in schema ext"
        " (declared in dmt_project.yml, so created whatever --select selects)",
    )
    desc = field(list(field(p, "steps"))[0], "description")
    assert desc.endswith("(declared in dmt_project.yml, so created whatever --select selects)")


def test_non_postgres_dialect_ignores_extensions_and_index_options():
    mt, _ = _deps()
    _, Duck = _dialect_classes()
    ix = mt.Index(
        name="ix_l", columns=["id"], unique=False, postgres={"method": "gin", "opclass": [None]}
    )
    p = migration_planner.plan(_manifest("duckdb", [ix]), _catalog("duckdb"), Duck())
    steps = list(field(p, "steps"))
    assert all(field(s, "kind") != "create_extension" for s in steps)
    index_sql = [q for q in _all_sql(p) if "INDEX" in q.upper() and "ix_l" in q]
    assert index_sql, "no create_index SQL for ix_l"
    for q in index_sql:
        assert "USING" not in q.upper()
    warnings = list(field(p, "warnings"))
    assert "extensions in dmt_project.yml are used only on PostgreSQL" in warnings
    assert warnings.count("extensions in dmt_project.yml are used only on PostgreSQL") == 1
    assert "index ix_l of core.t: its postgres options are not used on duckdb" in warnings