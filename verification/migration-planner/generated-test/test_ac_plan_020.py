# hotdocs-criterion: sha256:ceff43dd1168dca707d02de6a0720dae830311fa4a79101f5ecf114247da8283
"""AC-PLAN-020: a rename and a rebuild of one table.

Given the postgres dialect, an entity orders in schema core with renamed_from
was_orders and physical {"postgres": {"fillfactor": 70}}, the same entity
without physical options as previous, and a catalog holding core.was_orders
with the same columns and no core.orders, plan() renames core.was_orders to
orders before every statement of the rebuild; the rebuild's INSERT selects
from core.orders and its DROP TABLE drops core.orders; and no statement after
the rename mentions was_orders.
"""

import importlib.util
import inspect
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


def _gen_dir():
    return next(
        p for p in Path(migration_planner.__file__).resolve().parents
        if p.name == "gen"
    )


def _load_dependency(slug):
    gen = _gen_dir()
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    pkg = base / module_name / "__init__.py"
    path = flat if flat.is_file() else pkg
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _try_real_postgres_dialect():
    gen = _gen_dir()
    candidates = []
    for slug in ("dialect-postgres", "postgres-dialect", "dialect-postgresql"):
        if (gen / slug).is_dir():
            candidates.append(slug)
    for d in sorted(gen.iterdir()):
        if d.is_dir() and "postgres" in d.name and d.name not in candidates:
            candidates.append(d.name)
    for slug in candidates:
        module_name = slug.replace("-", "_")
        flat = gen / slug / (module_name + ".py")
        pkg = gen / slug / module_name / "__init__.py"
        if not (flat.is_file() or pkg.is_file()):
            continue
        try:
            module = _load_dependency(slug)
        except Exception:
            continue
        for attr in dir(module):
            obj = getattr(module, attr)
            if inspect.isclass(obj) and getattr(obj, "__module__", None) == module.__name__:
                if getattr(obj, "name", None) == "postgres":
                    try:
                        inst = obj()
                    except Exception:
                        continue
                    if getattr(inst, "name", None) == "postgres":
                        return inst
        for attr in ("dialect", "get_dialect", "make_dialect", "create_dialect"):
            fn = getattr(module, attr, None)
            if callable(fn):
                try:
                    inst = fn()
                except Exception:
                    continue
                if getattr(inst, "name", None) == "postgres":
                    return inst
    return None


def _postgres_dialect():
    real = _try_real_postgres_dialect()
    if real is not None:
        return real
    dialect_core = _load_dependency("dialect-core")
    base = dialect_core.BaseDialect()
    caps = base.capabilities
    caps_cls = type(caps)
    kwargs = {}
    for name in caps.__dataclass_fields__:
        kwargs[name] = getattr(caps, name)
    kwargs["dialect"] = "postgres"
    kwargs["not_valid"] = True
    pg_caps = caps_cls(**kwargs)

    class PostgresLike(dialect_core.BaseDialect):
        name = "postgres"
        variant = None

        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            self.name = "postgres"
            self.variant = None
            self.capabilities = pg_caps

        def validate_physical(self, options):
            return [
                "unknown physical option " + k
                for k in (options or {})
                if k != "fillfactor"
            ]

        def table_options(self, node):
            opts = (node.physical or {}).get("postgres") or {}
            if "fillfactor" in opts:
                return " WITH (fillfactor=" + str(opts["fillfactor"]) + ")"
            return ""

    return PostgresLike()


def _entity_columns(mt):
    return [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="qty", type="integer", nullable=True),
    ]


def _entity(mt, physical):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=_entity_columns(mt),
        physical=physical,
        renamed_from="was_orders",
        original_file_path="models/orders.yml",
    )


def _manifest(mt, node):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def _catalog(mt):
    node = mt.Node(
        unique_id="table.core.was_orders",
        resource_type="table",
        package=None,
        name="was_orders",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False,
                      meta={"physical_type": "BIGINT"}),
            mt.Column(name="qty", type="integer", nullable=True,
                      meta={"physical_type": "INTEGER"}),
        ],
        physical={},
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


Q = '"?'
REL_WAS = Q + "core" + Q + r"\." + Q + "was_orders" + Q
REL_ORDERS = Q + "core" + Q + r"\." + Q + "orders" + Q


def test_ac_plan_020_rename_then_rebuild_uses_new_name():
    mt = _load_dependency("manifest-types")
    dialect = _postgres_dialect()

    manifest = _manifest(mt, _entity(mt, {"postgres": {"fillfactor": 70}}))
    previous = _manifest(mt, _entity(mt, {}))
    catalog = _catalog(mt)

    p = migration_planner.plan(manifest, catalog, dialect, previous=previous)
    steps = list(field(p, "steps"))
    sqls = [field(s, "sql") for s in steps]
    assert sqls, "plan has no steps"

    rename_re = re.compile(
        r"^\s*ALTER TABLE\s+" + REL_WAS + r"\s+RENAME TO\s+" + Q + "orders" + Q + r"\s*;?\s*$",
        re.IGNORECASE,
    )
    rename_idx = [i for i, s in enumerate(sqls) if rename_re.match(s)]
    assert len(rename_idx) == 1, (
        "expected exactly one rename of core.was_orders to orders, got: " + repr(sqls)
    )
    r = rename_idx[0]

    rebuild_idx = [
        i for i, s in enumerate(steps)
        if field(s, "phase") == "rebuild" or field(s, "kind") == "rebuild_table"
    ]
    assert rebuild_idx, "plan has no rebuild statements: " + repr(sqls)
    assert all(r < i for i in rebuild_idx), (
        "rename must precede every rebuild statement: " + repr(sqls)
    )

    rebuild_sqls = [sqls[i] for i in rebuild_idx]

    insert_re = re.compile(
        r"^\s*INSERT INTO\b.*\bFROM\s+" + REL_ORDERS + r"\s*;?\s*$",
        re.IGNORECASE | re.DOTALL,
    )
    inserts = [s for s in rebuild_sqls if s.lstrip().upper().startswith("INSERT")]
    assert inserts, "rebuild has no INSERT: " + repr(rebuild_sqls)
    assert all(insert_re.match(s) for s in inserts), (
        "rebuild INSERT must select from core.orders: " + repr(inserts)
    )

    drop_re = re.compile(r"^\s*DROP TABLE\s+" + REL_ORDERS + r"\s*;?\s*$", re.IGNORECASE)
    drops = [s for s in rebuild_sqls if s.lstrip().upper().startswith("DROP TABLE")]
    assert drops, "rebuild has no DROP TABLE: " + repr(rebuild_sqls)
    assert all(drop_re.match(s) for s in drops), (
        "rebuild DROP TABLE must drop core.orders: " + repr(drops)
    )

    for s in sqls[r + 1:]:
        assert "was_orders" not in s, (
            "statement after the rename mentions was_orders: " + repr(s)
        )