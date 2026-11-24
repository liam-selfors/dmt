# hotdocs-criterion: sha256:d66f47128258a9017a1ee7c20d05519eaf7c28a846d0aa239fe5a96a75917f8a
import importlib.util
import sys
import types
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_MT_CACHE = {}


def _candidate_gen_dirs():
    dirs = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in [Path.cwd().resolve()] + list(Path.cwd().resolve().parents):
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in Path(__file__).resolve().parents:
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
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
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else pkg
        if path.is_file():
            try:
                mt = load_module(str(path), "manifest_types")
                break
            except Exception:
                mt = None
    _MT_CACHE["mt"] = mt
    return mt


def _column(**kw):
    fields = {
        "name": None,
        "type": None,
        "nullable": True,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }
    fields.update(kw)
    mt = _manifest_types()
    if mt is not None and hasattr(mt, "Column"):
        try:
            return mt.Column(**fields)
        except Exception:
            pass
    return types.SimpleNamespace(**fields)


def _key(**kw):
    fields = {"name": None, "columns": [], "enforcement": "auto"}
    fields.update(kw)
    mt = _manifest_types()
    if mt is not None and hasattr(mt, "KeyConstraint"):
        try:
            return mt.KeyConstraint(**fields)
        except Exception:
            pass
    return types.SimpleNamespace(**fields)


def _node(columns, primary_key=None):
    fields = dict(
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
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )
    mt = _manifest_types()
    if mt is not None and hasattr(mt, "Node"):
        try:
            return mt.Node(**fields)
        except Exception:
            pass
    return types.SimpleNamespace(**fields)


def _fixtures():
    d = dialect_core.BaseDialect()
    o = _node(
        [
            _column(name="id", type="integer", nullable=False),
            _column(name="legacy", type="string(10)"),
        ]
    )
    nw = _node(
        [
            _column(name="id", type="integer", nullable=False),
            _column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
        ],
        primary_key=_key(name="pk_orders", columns=["id"], enforcement="auto"),
    )
    return d, o, nw


def test_rebuild_table():
    d, o, nw = _fixtures()
    assert list(d.rebuild_table(o, nw, {"pk_orders": "native"})) == [
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")",
        "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
        "DROP TABLE core.orders",
        "ALTER TABLE core.orders__dmt_new RENAME TO orders",
    ]


def test_add_constraint_informational():
    d, o, nw = _fixtures()
    k = {"name": "uq_o", "columns": ["id"]}
    assert list(d.add_constraint(o, "unique", k, "informational")) == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_create_index():
    d, o, nw = _fixtures()
    i = {"name": "ix_o", "columns": ["id", "legacy"], "unique": False}
    assert list(d.create_index(o, i)) == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]
    u = {"name": "ix_o", "columns": ["id"], "unique": True}
    assert list(d.create_index(o, u)) == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


def test_drop_index():
    d, o, nw = _fixtures()
    assert list(d.drop_index(o, "ix_o")) == ["DROP INDEX core.ix_o"]


def test_grant_select():
    d, o, nw = _fixtures()
    g = {"privilege": "select", "to": ["analyst", "bi"]}
    assert list(d.grant(o, g)) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]


def test_grant_all():
    d, o, nw = _fixtures()
    g = {"privilege": "all", "to": ["admin"]}
    assert list(d.grant(o, g)) == ["GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"]


def test_revoke():
    d, o, nw = _fixtures()
    g = {"privilege": "select", "to": ["bi"]}
    assert list(d.revoke(o, g)) == ["REVOKE SELECT ON TABLE core.orders FROM bi"]