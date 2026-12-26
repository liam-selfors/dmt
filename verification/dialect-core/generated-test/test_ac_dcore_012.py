# hotdocs-criterion: sha256:6f33e44686bc519f46cb5ca38d3a8903a94e8d91d0599f08c760b3f27d4f9fbb
import copy
import dataclasses
import importlib.util
import sys
import types
from pathlib import Path

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


_MT_CACHE = {}


def _candidate_gen_dirs():
    dirs = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
    except Exception:
        pass
    for base in [Path.cwd()] + list(Path.cwd().parents):
        g = base / "gen"
        if g.is_dir():
            dirs.append(g)
    try:
        here = Path(__file__).resolve()
        for base in here.parents:
            g = base / "gen"
            if g.is_dir():
                dirs.append(g)
    except Exception:
        pass
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def _manifest_types():
    if "mt" in _MT_CACHE:
        return _MT_CACHE["mt"]
    mt = None
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        mt = existing
    if mt is None:
        for g in _candidate_gen_dirs():
            base = g / "manifest-types"
            flat = base / "manifest_types.py"
            pkg = base / "manifest_types" / "__init__.py"
            path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
            if path is None:
                continue
            try:
                mt = load_module(str(path.resolve()), "manifest_types")
                break
            except Exception:
                mt = None
    _MT_CACHE["mt"] = mt
    return mt


def _build(cls_name, **kwargs):
    mt = _manifest_types()
    cls = getattr(mt, cls_name, None) if mt is not None else None
    if cls is not None:
        try:
            names = {f.name for f in dataclasses.fields(cls)}
            return cls(**{k: v for k, v in kwargs.items() if k in names})
        except TypeError:
            return cls(**kwargs)
    return types.SimpleNamespace(**kwargs)


def _column(name, type_, nullable=True, default=None):
    return _build(
        "Column",
        name=name,
        type=type_,
        nullable=nullable,
        default=default,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _node(columns, primary_key=None, indexes=None):
    return _build(
        "Node",
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=list(indexes or []),
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


@pytest.fixture
def o():
    return _node([
        _column("id", "integer", nullable=False),
        _column("legacy", "string(10)"),
    ])


def _nw(indexes=None):
    return _node(
        [
            _column("id", "integer", nullable=False),
            _column("amount", "decimal(10,2)", nullable=False, default="0"),
        ],
        primary_key=_build("KeyConstraint", name="pk_orders", columns=["id"], enforcement="auto"),
        indexes=indexes,
    )


@pytest.fixture
def nw():
    return _nw()


@pytest.fixture
def nwi():
    return _nw([_build("Index", name="ix_amount", columns=["amount"], unique=False)])


CREATE_NEW = (
    "CREATE TABLE core.orders__dmt_new (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")"
)

REBUILD = [
    CREATE_NEW,
    "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
    "DROP TABLE core.orders",
    "ALTER TABLE core.orders__dmt_new RENAME TO orders",
]


def test_rebuild_table(d, o, nw):
    assert list(d.rebuild_table(o, nw, {"pk_orders": "native"})) == REBUILD


def test_rebuild_table_with_index(d, o, nwi):
    assert list(d.rebuild_table(o, nwi, {"pk_orders": "native"})) == REBUILD + [
        "CREATE INDEX ix_amount ON core.orders (amount)"
    ]


def test_create_table_without_indexes(d, nwi):
    assert list(d.create_table(nwi, {"pk_orders": "native"}, indexes=False)) == [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")"
    ]


def test_add_constraint_informational(d, o):
    k = {"name": "uq_o", "columns": ["id"]}
    assert list(d.add_constraint(o, "unique", k, "informational")) == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_create_index(d, o):
    i = {"name": "ix_o", "columns": ["id", "legacy"], "unique": False}
    assert list(d.create_index(o, i)) == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]
    u = {"name": "ix_o", "columns": ["id"], "unique": True}
    assert list(d.create_index(o, u)) == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


def test_drop_index(d, o):
    assert list(d.drop_index(o, "ix_o")) == ["DROP INDEX core.ix_o"]


def test_grant_select(d, o):
    g = {"privilege": "select", "to": ["analyst", "bi"]}
    assert list(d.grant(o, g)) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]


def test_grant_all(d, o):
    g = {"privilege": "all", "to": ["admin"]}
    assert list(d.grant(o, g)) == ["GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"]


def test_revoke(d, o):
    g = {"privilege": "select", "to": ["bi"]}
    assert list(d.revoke(o, g)) == ["REVOKE SELECT ON TABLE core.orders FROM bi"]