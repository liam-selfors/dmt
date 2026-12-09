# hotdocs-criterion: sha256:213cf55e4edb2750cac68757b9b737b6c15ee176a123f206a088264e59c547ff
import importlib.util
import os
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


def _candidate_roots():
    roots = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                roots.append(p)
            roots.append(p / "gen")
    except Exception:
        pass
    try:
        roots.insert(0, Path(os.getcwd()).resolve() / "gen")
    except Exception:
        pass
    seen = []
    for r in roots:
        if r not in seen:
            seen.append(r)
    return seen


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for root in _candidate_roots():
        base = root / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    return None, module_name


_MT_CACHE = {}


def _manifest_types():
    if "mt" in _MT_CACHE:
        return _MT_CACHE["mt"]
    mt = None
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        mt = existing
    else:
        path, module_name = _dependency_path("manifest-types")
        if path is not None:
            try:
                mt = load_module(str(path), module_name)
            except Exception:
                mt = None
    _MT_CACHE["mt"] = mt
    return mt


def _column(**kw):
    mt = _manifest_types()
    if mt is not None:
        return mt.Column(**kw)
    base = {"name": None, "type": None, "nullable": True, "default": None,
            "identity": False, "description": "", "classification": None,
            "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None}
    base.update(kw)
    return types.SimpleNamespace(**base)


def _key(**kw):
    mt = _manifest_types()
    if mt is not None:
        return mt.KeyConstraint(**kw)
    base = {"name": None, "columns": [], "enforcement": "auto"}
    base.update(kw)
    return types.SimpleNamespace(**base)


def _index(**kw):
    mt = _manifest_types()
    if mt is not None:
        return mt.Index(**kw)
    base = {"name": None, "columns": [], "unique": False}
    base.update(kw)
    return types.SimpleNamespace(**base)


def _node(columns, primary_key=None, indexes=None):
    kw = dict(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=columns,
        primary_key=primary_key,
        indexes=list(indexes or []),
        original_file_path="models/orders.yml",
    )
    mt = _manifest_types()
    if mt is not None:
        return mt.Node(**kw)
    base = {"unique_id": None, "resource_type": None, "package": None,
            "name": None, "database": None, "schema": None, "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None,
            "meta": {}, "columns": [], "primary_key": None, "unique_keys": [],
            "foreign_keys": [], "checks": [], "indexes": [], "physical": {},
            "grants": [], "renamed_from": None, "original_file_path": None}
    base.update(kw)
    return types.SimpleNamespace(**base)


def make_o():
    return _node([
        _column(name="id", type="integer", nullable=False),
        _column(name="legacy", type="string(10)"),
    ])


def make_nw(with_index=False):
    indexes = []
    if with_index:
        indexes = [_index(name="ix_amount", columns=["amount"], unique=False)]
    return _node(
        [
            _column(name="id", type="integer", nullable=False),
            _column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
        ],
        primary_key=_key(name="pk_orders", columns=["id"], enforcement="auto"),
        indexes=indexes,
    )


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


def test_rebuild_table_without_indexes():
    d = dialect_core.BaseDialect()
    assert list(d.rebuild_table(make_o(), make_nw(), {"pk_orders": "native"})) == REBUILD


def test_rebuild_table_with_index():
    d = dialect_core.BaseDialect()
    result = d.rebuild_table(make_o(), make_nw(with_index=True), {"pk_orders": "native"})
    assert list(result) == REBUILD + ["CREATE INDEX ix_amount ON core.orders (amount)"]


def test_create_table_without_indexes():
    d = dialect_core.BaseDialect()
    result = d.create_table(make_nw(with_index=True), {"pk_orders": "native"}, indexes=False)
    expected = [
        "CREATE TABLE core.orders (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")"
    ]
    assert list(result) == expected


def test_add_constraint_informational():
    d = dialect_core.BaseDialect()
    result = d.add_constraint(make_o(), "unique", {"name": "uq_o", "columns": ["id"]}, "informational")
    assert list(result) == ["ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"]


def test_create_index():
    d = dialect_core.BaseDialect()
    o = make_o()
    result = d.create_index(o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": False})
    assert list(result) == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]
    result = d.create_index(o, {"name": "ix_o", "columns": ["id"], "unique": True})
    assert list(result) == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


def test_drop_index():
    d = dialect_core.BaseDialect()
    assert list(d.drop_index(make_o(), "ix_o")) == ["DROP INDEX core.ix_o"]


def test_grant_and_revoke():
    d = dialect_core.BaseDialect()
    o = make_o()
    assert list(d.grant(o, {"privilege": "select", "to": ["analyst", "bi"]})) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]
    assert list(d.grant(o, {"privilege": "all", "to": ["admin"]})) == [
        "GRANT ALL PRIVILEGES ON TABLE core.orders TO admin",
    ]
    assert list(d.revoke(o, {"privilege": "select", "to": ["bi"]})) == [
        "REVOKE SELECT ON TABLE core.orders FROM bi",
    ]