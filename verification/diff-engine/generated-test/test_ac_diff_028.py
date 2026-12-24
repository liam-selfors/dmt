# hotdocs-criterion: sha256:7a1f2f6fca05334715e0c60db00e7e4e0bf6b474fa85c1a3fd01c7929a86d7b7
import importlib.util
import os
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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    here = Path(diff_engine.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            roots.append(parent)
        roots.append(parent / "gen")
    roots.append(Path.cwd() / "gen")
    roots.append(Path(__file__).resolve().parent / "gen")
    for parent in Path(__file__).resolve().parents:
        roots.append(parent / "gen")
    out = []
    for root in roots:
        base = root / slug
        out.append(base / (module_name + ".py"))
        out.append(base / module_name / "__init__.py")
    return out


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for path in _candidate_paths(slug):
        if path.is_file():
            return load_module(str(path), module_name)
    raise RuntimeError("cannot locate dependency " + repr(slug))


TYPES = {
    "a": "uuid",
    "b": "integer",
    "c": "string",
    "d": "boolean",
    "e": "date",
    "f": "decimal(10,2)",
    "g": "string",
}

PRINTED = {
    "a": "gen_random_uuid()",
    "b": "(1 + 1)",
    "c": "lower('X'::text)",
    "d": "true",
    "e": "('2020-01-01'::date + 1)",
    "f": "(5 / 2)",
    "g": "'a'::text",
}

DESIRED = {
    "a": "GEN_RANDOM_UUID ( )",
    "b": "1+1",
    "c": "lower('X')",
    "d": "true",
    "e": "'2020-01-01'::date + 1",
    "f": "'5'::numeric / 2",
    "g": "'a'",
}

ORDER = ["a", "b", "c", "d", "e", "f", "g"]


def _make_pg():
    dialect_core = _dep("dialect-core")

    class Pg(dialect_core.BaseDialect):
        name = "postgres"

    pg = Pg()
    try:
        pg.name = "postgres"
    except Exception:
        pass
    assert pg.name == "postgres"
    return pg


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _catalog(mt, pg, with_printed):
    cols = []
    for n in ORDER:
        cols.append(
            mt.Column(
                name=n,
                type=TYPES[n],
                nullable=True,
                default=pg.normalize_default(PRINTED[n]),
                identity=False,
                description="",
                default_printed=PRINTED[n] if with_printed else None,
            )
        )
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        description="",
        columns=cols,
        original_file_path=None,
    )
    return _manifest(mt, None, {"table.core.t": node})


def _desired(mt):
    cols = []
    for n in ORDER:
        cols.append(
            mt.Column(
                name=n,
                type=TYPES[n],
                nullable=True,
                default=DESIRED[n],
                identity=False,
                description="",
                default_sql=True,
            )
        )
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        description="",
        columns=cols,
        original_file_path="models/t.yml",
    )
    return _manifest(mt, "shop", {"entity.shop.t": node})


def _default_changes(cs):
    return [c for c in field(cs, "changes") if field(c, "kind") == "alter_column_default"]


def test_ac_diff_028_raw_defaults_compared_with_printed_text():
    mt = _dep("manifest-types")
    pg = _make_pg()
    catalog = _catalog(mt, pg, True)
    manifest = _desired(mt)
    modes = {"entity.shop.t": {}}

    cs = diff_engine.diff(manifest, catalog, pg, modes)
    changes = _default_changes(cs)
    assert len(changes) == 3, [(field(c, "column"), field(c, "detail")) for c in changes]

    by_col = {field(c, "column"): field(c, "detail") for c in changes}
    assert set(by_col) == {"c", "f", "g"}
    assert dict(by_col["c"]) == {"from": "lower('X'::text)", "to": "lower('X')", "sql": True}
    assert dict(by_col["f"]) == {"from": "(5 / 2)", "to": "'5'::numeric / 2", "sql": True}
    assert dict(by_col["g"]) == {"from": "'a'::text", "to": "'a'", "sql": True}


def test_ac_diff_028_falls_back_to_default_when_printed_is_none():
    mt = _dep("manifest-types")
    pg = _make_pg()
    catalog = _catalog(mt, pg, False)
    manifest = _desired(mt)
    modes = {"entity.shop.t": {}}

    cs = diff_engine.diff(manifest, catalog, pg, modes)
    changes = _default_changes(cs)
    cols = [field(c, "column") for c in changes]
    assert "e" not in cols, [(field(c, "column"), field(c, "detail")) for c in changes]