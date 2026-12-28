# hotdocs-criterion: sha256:81d8957fcaa1f2a6fb17dedf7c8781e7c1a8eb15083e7cc1b543e18dc1bed37f
import dataclasses
import importlib.util
import os
import re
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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    starts = [Path(migration_planner.__file__).resolve(), Path.cwd().resolve()]
    seen = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p in seen:
                continue
            seen.append(p)
            gens = [p] if p.name == "gen" else [p / "gen"]
            for g in gens:
                base = g / slug
                flat = base / (module_name + ".py")
                if flat.is_file():
                    return flat
                pkg = base / module_name / "__init__.py"
                if pkg.is_file():
                    return pkg
    raise AssertionError("cannot locate dependency " + slug)


def load_dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _make_pg(dc):
    class Pg(dc.BaseDialect):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            for attr, value in (("name", "postgres"), ("variant", None)):
                try:
                    setattr(self, attr, value)
                except AttributeError:
                    pass
            self.capabilities = dataclasses.replace(
                dc.BaseDialect.capabilities, dialect="postgres", indexes=True
            )

        def fold_identifier(self, name):
            return name.lower()

        def create_extension(self, name, schema):
            return [
                "CREATE EXTENSION IF NOT EXISTS " + name
                + (" SCHEMA " + schema if schema else "")
            ]

        def create_index(self, n, i):
            pg = None
            if isinstance(i, dict):
                pg = i.get("postgres")
            else:
                pg = getattr(i, "postgres", None)
            opclasses = []
            if pg:
                opclasses = (
                    pg.get("opclass") if isinstance(pg, dict) else getattr(pg, "opclass", None)
                ) or []
            cols = []
            for pos, col in enumerate(field(i, "columns")):
                text = self.quote_identifier(col)
                if pos < len(opclasses) and opclasses[pos]:
                    text = text + " " + opclasses[pos]
                cols.append(text)
            unique = "UNIQUE " if field(i, "unique") else ""
            return [
                "CREATE " + unique + "INDEX " + self.quote_identifier(field(i, "name"))
                + " ON " + self.relation(n) + " (" + ", ".join(cols) + ")"
            ]

        def validate_physical(self, options):
            return [
                "unknown physical option " + str(k)
                for k in (options or {})
                if k != "fillfactor"
            ]

    Pg.name = "postgres"
    Pg.variant = None
    return Pg


def _columns(mt, catalog=False):
    specs = [("id", "integer", "INTEGER"), ("amount", "bigint", "BIGINT")]
    cols = []
    for name, typ, phys in specs:
        kwargs = dict(name=name, type=typ, nullable=True, default=None)
        if catalog:
            kwargs["meta"] = {"physical_type": phys}
        cols.append(mt.Column(**kwargs))
    return cols


def _entity(mt, physical):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=_columns(mt),
        physical=physical,
        renamed_from="was_orders",
        original_file_path="models/orders.yml",
    )


def _manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_plan_020_rename_before_rebuild():
    mt = load_dependency("manifest-types")
    dc = load_dependency("dialect-core")
    Pg = _make_pg(dc)

    manifest = _manifest(mt, {"entity.shop.orders": _entity(mt, {"postgres": {"fillfactor": 70}})})
    previous = _manifest(mt, {"entity.shop.orders": _entity(mt, {})})
    catalog_node = mt.Node(
        unique_id="table.core.was_orders",
        resource_type="table",
        package=None,
        name="was_orders",
        database=None,
        schema="core",
        columns=_columns(mt, catalog=True),
        original_file_path=None,
    )
    catalog = _manifest(mt, {"table.core.was_orders": catalog_node}, project_name=None)

    p = migration_planner.plan(manifest, catalog, Pg(), previous=previous)
    steps = list(field(p, "steps"))
    sqls = [" ".join(str(field(s, "sql")).split()) for s in steps]
    kinds = [field(s, "kind") for s in steps]

    rename_idx = [
        i for i, sql in enumerate(sqls)
        if re.search(r"ALTER TABLE core\.was_orders RENAME TO orders\b(?!__)", sql)
    ]
    assert len(rename_idx) == 1, sqls
    r = rename_idx[0]

    rebuild_idx = [i for i, k in enumerate(kinds) if k == "rebuild_table"]
    assert rebuild_idx, (kinds, sqls)
    assert all(r < i for i in rebuild_idx), (kinds, sqls)

    rebuild_sqls = [sqls[i] for i in rebuild_idx]
    inserts = [s for s in rebuild_sqls if s.upper().startswith("INSERT")]
    assert len(inserts) == 1, rebuild_sqls
    assert re.search(r"\bFROM core\.orders\b(?!__)", inserts[0]), inserts[0]

    drops = [s for s in rebuild_sqls if s.upper().startswith("DROP TABLE")]
    assert len(drops) == 1, rebuild_sqls
    assert drops[0] == "DROP TABLE core.orders", drops[0]

    for sql in sqls[r + 1:]:
        assert "was_orders" not in sql.lower(), sql