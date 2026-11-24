# hotdocs-criterion: sha256:261fbbb5704658b9a9e5fd99e4da20eed0a06c12f249d092656be44606811739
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


def _gen_dirs():
    dirs = []
    try:
        here = Path(dialect_core.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                dirs.append(p)
    except Exception:
        pass
    try:
        dirs.append(Path.cwd() / "gen")
    except Exception:
        pass
    try:
        for p in Path(__file__).resolve().parents:
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    return dirs


_MT_CACHE = {}


def _manifest_types():
    if "mt" in _MT_CACHE:
        return _MT_CACHE["mt"]
    mt = None
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Column"):
        mt = existing
    if mt is None:
        for gen in _gen_dirs():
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
    mt = _manifest_types()
    if mt is not None:
        try:
            return mt.Column(**kw)
        except Exception:
            pass
    fields = {
        "name": None, "type": None, "nullable": True, "default": None,
        "identity": False, "description": "", "classification": None,
        "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None,
    }
    fields.update(kw)
    return types.SimpleNamespace(**fields)


def _key(**kw):
    mt = _manifest_types()
    if mt is not None:
        try:
            return mt.KeyConstraint(**kw)
        except Exception:
            pass
    fields = {"name": None, "columns": [], "enforcement": "auto"}
    fields.update(kw)
    return types.SimpleNamespace(**fields)


def _node(columns, primary_key=None):
    kw = dict(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        columns=columns,
        primary_key=primary_key,
        original_file_path="models/orders.yml",
    )
    mt = _manifest_types()
    if mt is not None:
        try:
            return mt.Node(**kw)
        except Exception:
            pass
    fields = {
        "unique_id": None, "resource_type": None, "package": None, "name": None,
        "database": None, "schema": None, "source_name": None, "description": "",
        "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": [], "primary_key": None, "unique_keys": [], "foreign_keys": [],
        "checks": [], "indexes": [], "physical": {}, "grants": [],
        "renamed_from": None, "original_file_path": None,
    }
    fields.update(kw)
    return types.SimpleNamespace(**fields)


def _old():
    return _node([
        _column(name="id", type="integer", nullable=False),
        _column(name="legacy", type="string(10)"),
    ])


def _new():
    return _node(
        [
            _column(name="id", type="integer", nullable=False),
            _column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
        ],
        primary_key=_key(name="pk_orders", columns=["id"]),
    )


def test_ac_dcore_012_rebuild_table():
    d = dialect_core.BaseDialect()
    assert list(d.rebuild_table(_old(), _new(), {"pk_orders": "native"})) == [
        "CREATE TABLE core.orders__dmt_new (\n"
        "  id INTEGER NOT NULL,\n"
        "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
        "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
        ")",
        "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
        "DROP TABLE core.orders",
        "ALTER TABLE core.orders__dmt_new RENAME TO orders",
    ]


def test_ac_dcore_012_add_constraint_informational():
    d = dialect_core.BaseDialect()
    assert list(d.add_constraint(_old(), "unique", {"name": "uq_o", "columns": ["id"]}, "informational")) == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_ac_dcore_012_indexes():
    d = dialect_core.BaseDialect()
    o = _old()
    assert list(d.create_index(o, {"name": "ix_o", "columns": ["id", "legacy"], "unique": False})) == [
        "CREATE INDEX ix_o ON core.orders (id, legacy)"
    ]
    assert list(d.create_index(o, {"name": "ix_o", "columns": ["id"], "unique": True})) == [
        "CREATE UNIQUE INDEX ix_o ON core.orders (id)"
    ]
    assert list(d.drop_index(o, "ix_o")) == ["DROP INDEX core.ix_o"]


def test_ac_dcore_012_grants():
    d = dialect_core.BaseDialect()
    o = _old()
    assert list(d.grant(o, {"privilege": "select", "to": ["analyst", "bi"]})) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]
    assert list(d.grant(o, {"privilege": "all", "to": ["admin"]})) == [
        "GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"
    ]
    assert list(d.revoke(o, {"privilege": "select", "to": ["bi"]})) == [
        "REVOKE SELECT ON TABLE core.orders FROM bi"
    ]