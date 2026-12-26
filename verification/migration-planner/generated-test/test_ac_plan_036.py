# hotdocs-criterion: sha256:9ea0830b921bf7f823d259812a738ec5a334111db2ad600d24c271786d0d38be
import dataclasses
import importlib.util
import sys
from pathlib import Path

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_candidates():
    out = []
    try:
        for p in Path(migration_planner.__file__).resolve().parents:
            if p.name == "gen":
                out.append(p)
    except Exception:
        pass
    for p in Path(__file__).resolve().parents:
        if p.name == "gen":
            out.append(p)
        out.append(p / "gen")
    out.append(Path.cwd() / "gen")
    seen = []
    for c in out:
        if c not in seen:
            seen.append(c)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for g in _gen_candidates():
        base = g / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("cannot find dependency " + slug)


_CACHE = {}


def _load_dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _CACHE[slug] = existing
        return existing
    mod = load_module(str(_dep_path(slug)), module_name)
    _CACHE[slug] = mod
    return mod


def _mt():
    return _load_dep("manifest-types")


def _dc():
    return _load_dep("dialect-core")


def _named_dialect(dialect_name, with_extension):
    dc = _dc()
    attrs = {"name": dialect_name}

    def __init__(self, *, quoting=False):
        dc.BaseDialect.__init__(self, quoting=quoting)
        try:
            self.name = dialect_name
        except AttributeError:
            pass
        caps = self.capabilities
        self.capabilities = dataclasses.replace(caps, dialect=dialect_name, indexes=True)

    attrs["__init__"] = __init__
    if with_extension:
        def create_extension(self, name, schema):
            return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]

        attrs["create_extension"] = create_extension
    cls = type("Pg" if with_extension else "Duck", (dc.BaseDialect,), attrs)
    return cls()


EXTENSIONS = [
    {"name": "pg_trgm", "schema": "ext"},
    {"name": "citext", "schema": None},
    {"name": "btree_gin", "schema": "a"},
]

UID = "entity.shop.t"


def _manifest(adapter_type, indexes):
    mt = _mt()
    node = mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[mt.Column(name="id", type="integer", nullable=False)],
        indexes=indexes,
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: node},
        api=None,
        platform={"postgres": {"extensions": [dict(e) for e in EXTENSIONS]}},
    )


def _catalog(adapter_type, platform):
    mt = _mt()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
        api=None,
        platform=platform,
    )


def _pg_catalog():
    return _catalog(
        "postgres",
        {"postgres": {"extensions": [
            {"name": "citext", "schema": "public"},
            {"name": "btree_gin", "schema": "public"},
        ], "opclasses": []}},
    )


def _sql_list(step):
    sql = field(step, "sql")
    if isinstance(sql, (list, tuple)):
        return list(sql)
    return [sql]


def _check_first_extension_group(p, dialect, expected_description):
    steps = list(field(p, "steps"))
    assert steps, "plan has no steps"
    groups = migration_planner.group_steps(steps)
    first = groups[0]
    assert field(first, "kind") == "create_extension"
    assert field(first, "classification") == "additive"
    assert field(first, "unique_id") is None
    assert field(first, "description") == expected_description
    group_steps = list(field(first, "steps"))
    for s in group_steps:
        assert field(s, "kind") == "create_extension"
        assert field(s, "relation_key") is None
        assert field(s, "unique_id") is None
    joined = "\n".join(x for s in group_steps for x in _sql_list(s))
    schema_sql = dialect.create_schema("ext")[0]
    ext_sql = "CREATE EXTENSION IF NOT EXISTS pg_trgm SCHEMA ext"
    assert schema_sql in joined
    assert ext_sql in joined
    assert joined.index(schema_sql) < joined.index(ext_sql)
    stripped = joined.replace(schema_sql, "", 1).replace(ext_sql, "", 1)
    assert stripped.strip(" ;\n") == ""

    ext_positions = [i for i, s in enumerate(steps) if field(s, "kind") == "create_extension"]
    schema_positions = [i for i, s in enumerate(steps) if field(s, "kind") == "create_schema"]
    assert schema_positions, "expected a create_schema step for core"
    assert max(ext_positions) < min(schema_positions)
    assert ext_positions == list(range(len(ext_positions)))

    for s in steps:
        desc = field(s, "description") or ""
        assert "citext" not in desc
        assert "btree_gin" not in desc
        for stmt in _sql_list(s):
            low = (stmt or "").lower()
            assert not ("extension" in low and ("citext" in low or "btree_gin" in low))
    return steps


def test_ac_plan_036_postgres_extensions():
    dialect = _named_dialect("postgres", True)
    p = migration_planner.plan(_manifest("postgres", []), _pg_catalog(), dialect)
    _check_first_extension_group(p, dialect, "create extension pg_trgm in schema ext")
    warnings = list(field(p, "warnings"))
    assert "extension btree_gin is installed in schema public, not a; dmt doesn't move it" in warnings


def test_ac_plan_036_postgres_extensions_with_select():
    dialect = _named_dialect("postgres", True)
    p = migration_planner.plan(_manifest("postgres", []), _pg_catalog(), dialect, select=[UID])
    expected = ("create extension pg_trgm in schema ext"
                " (declared in dmt_project.yml, so created whatever --select selects)")
    steps = _check_first_extension_group(p, dialect, expected)
    assert field(steps[0], "description").endswith(
        "(declared in dmt_project.yml, so created whatever --select selects)")


def test_ac_plan_036_other_dialect():
    mt = _mt()
    dialect = _named_dialect("duckdb", False)
    index = mt.Index(name="ix_l", columns=["id"], unique=False,
                     postgres={"method": "gin", "opclass": [None]})
    catalog = _catalog("duckdb", None)
    p = migration_planner.plan(_manifest("duckdb", [index]), catalog, dialect)
    steps = list(field(p, "steps"))
    assert all(field(s, "kind") != "create_extension" for s in steps)
    index_sql = [stmt for s in steps for stmt in _sql_list(s)
                 if stmt and "INDEX" in stmt.upper() and "ix_l" in stmt]
    assert index_sql, "expected the create_index SQL for ix_l"
    for stmt in index_sql:
        assert "USING" not in stmt.upper()
    for s in steps:
        for stmt in _sql_list(s):
            assert "EXTENSION" not in (stmt or "").upper()
    warnings = list(field(p, "warnings"))
    assert warnings.count("extensions in dmt_project.yml are used only on PostgreSQL") == 1
    assert "index ix_l of core.t: its postgres options are not used on duckdb" in warnings