# hotdocs-criterion: sha256:4f1da8e26b3a76235d922523f732f260ac5803e211ce68c39cceca619b09eae6
import dataclasses
import importlib.util
import os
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
    cands = []
    try:
        here = Path(migration_planner.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                cands.append(p)
    except Exception:
        pass
    try:
        cwd = Path(os.getcwd()).resolve()
        for p in [cwd] + list(cwd.parents):
            g = p / "gen"
            if g.is_dir():
                cands.append(g)
            if p.name == "gen":
                cands.append(p)
    except Exception:
        pass
    try:
        here = Path(__file__).resolve()
        for p in here.parents:
            g = p / "gen"
            if g.is_dir():
                cands.append(g)
    except Exception:
        pass
    seen = []
    for c in cands:
        if c not in seen:
            seen.append(c)
    return seen


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None:
        return existing
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


def _deps():
    return _load_dep("manifest-types"), _load_dep("dialect-core")


def _make_pg(dialect_core):
    BaseDialect = dialect_core.BaseDialect

    class Pg(BaseDialect):
        name = "postgres"
        variant = None
        capabilities = dataclasses.replace(
            BaseDialect.capabilities, dialect="postgres", indexes=True
        )

        def fold_identifier(self, name):
            return name.lower()

        def create_extension(self, name, schema):
            return ["CREATE EXTENSION IF NOT EXISTS " + name + (" SCHEMA " + schema if schema else "")]

        def create_index(self, n, i):
            pg = i.get("postgres") if isinstance(i, dict) else getattr(i, "postgres", None)
            opclasses = []
            if pg:
                opclasses = (pg.get("opclass") if isinstance(pg, dict) else getattr(pg, "opclass", None)) or []
            cols = []
            for idx, c in enumerate(field(i, "columns")):
                item = self.quote_identifier(c)
                if idx < len(opclasses) and opclasses[idx]:
                    item = item + " " + opclasses[idx]
                cols.append(item)
            unique = "UNIQUE " if field(i, "unique") else ""
            return [
                "CREATE " + unique + "INDEX " + self.quote_identifier(field(i, "name"))
                + " ON " + self.relation(n) + " (" + ", ".join(cols) + ")"
            ]

    return Pg()


DECLARED_EXTENSIONS = [
    {"name": "pg_trgm", "schema": "Ext"},
    {"name": "citext", "schema": "Ext"},
    {"name": "hstore", "schema": "EXT"},
]

CATALOG_EXTENSIONS = [
    {"name": "citext", "schema": "Ext"},
    {"name": "hstore", "schema": "ext"},
]


def _entity(mt, name, schema):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema=schema,
        columns=[mt.Column(name="id", type="integer")],
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt):
    nodes = {
        "entity.shop.b": _entity(mt, "b", "Sales"),
        "entity.shop.c": _entity(mt, "c", "My Sales"),
    }
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
        platform={"postgres": {"extensions": [dict(e) for e in DECLARED_EXTENSIONS]}},
    )


def _catalog(mt, schemas):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={},
        platform={
            "postgres": {
                "extensions": [dict(e) for e in CATALOG_EXTENSIONS],
                "opclasses": [],
                "schemas": list(schemas),
            }
        },
    )


def _steps(p):
    return list(field(p, "steps"))


def _create_schema_steps(p):
    return [s for s in _steps(p) if field(s, "kind") == "create_schema"]


def _pg_trgm_steps(p):
    return [
        s for s in _steps(p)
        if field(s, "description") == "create extension pg_trgm in schema Ext"
    ]


def test_ac_plan_043_existing_schemas_by_stored_name():
    mt, dc = _deps()
    dialect = _make_pg(dc)
    p = migration_planner.plan(_manifest(mt), _catalog(mt, ["public", "Sales", "My Sales", "Ext"]), dialect)

    cs = _create_schema_steps(p)
    assert len(cs) == 1, [field(s, "sql") for s in cs]
    expected_sales = dialect.create_schema("Sales")
    assert len(expected_sales) == 1
    assert field(cs[0], "sql") == expected_sales[0]

    ext_steps = _pg_trgm_steps(p)
    assert len(ext_steps) == 2, [field(s, "sql") for s in ext_steps]
    expected_ext_schema = dialect.create_schema("Ext")
    assert len(expected_ext_schema) == 1
    assert field(ext_steps[0], "sql") == expected_ext_schema[0]
    second = field(ext_steps[1], "sql")
    assert second.startswith("CREATE EXTENSION")
    assert "pg_trgm" in second
    all_steps = _steps(p)
    i0 = all_steps.index(ext_steps[0])
    i1 = all_steps.index(ext_steps[1])
    assert i0 < i1

    for s in all_steps:
        text = (field(s, "description") or "") + " " + (field(s, "sql") or "")
        assert "citext" not in text
        assert "hstore" not in text

    warnings = list(field(p, "warnings"))
    assert "extension citext is installed in schema Ext, not Ext; dmt doesn't move it" in warnings
    assert not any("hstore" in w for w in warnings)


def test_ac_plan_043_lowercase_stored_schemas():
    mt, dc = _deps()
    dialect = _make_pg(dc)
    p = migration_planner.plan(_manifest(mt), _catalog(mt, ["public", "sales", "ext"]), dialect)

    cs = _create_schema_steps(p)
    sqls = [field(s, "sql") for s in cs]
    expected_my_sales = dialect.create_schema("My Sales")
    expected_sales = dialect.create_schema("Sales")
    assert len(cs) == 1, sqls
    assert sqls[0] == expected_my_sales[0]
    assert expected_sales[0] not in sqls

    ext_steps = _pg_trgm_steps(p)
    assert len(ext_steps) == 1, [field(s, "sql") for s in ext_steps]
    only = field(ext_steps[0], "sql")
    assert only.startswith("CREATE EXTENSION")
    assert "pg_trgm" in only