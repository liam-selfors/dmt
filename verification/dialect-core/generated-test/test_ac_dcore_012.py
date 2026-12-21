# hotdocs-criterion: sha256:7ed1160914b311d007a8cdb8b792c5dc7eb37a7f0e6c034d6e2837df21062766
"""AC-DCORE-012 (covers R-DCORE-005): BaseDialect rebuild, index, constraint and grant renderers."""
import importlib.util
import sys
import types
from pathlib import Path

import pytest

import dialect_core

TYPE_NAMES = ("Node", "Column", "KeyConstraint", "Index", "Grant")


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _has_types(obj):
    try:
        return all(isinstance(getattr(obj, n, None), type) for n in TYPE_NAMES)
    except Exception:
        return False


def _find_loaded():
    # 1. dialect_core itself, or a module it holds as an attribute
    if _has_types(dialect_core):
        return dialect_core
    for value in list(vars(dialect_core).values()):
        if isinstance(value, types.ModuleType) and _has_types(value):
            return value
    # 2. the documented shared module name
    existing = sys.modules.get("manifest_types")
    if existing is not None and _has_types(existing):
        return existing
    # 3. any already loaded module that carries the manifest types
    for value in list(sys.modules.values()):
        if isinstance(value, types.ModuleType) and _has_types(value):
            return value
    return None


def _catalog_node():
    rows = {
        "tables": [{"table_schema": "core", "table_name": "orders", "comment": None}],
        "columns": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "INTEGER",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            }
        ],
        "key_constraints": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "constraint_name": "pk_orders",
                "constraint_type": "PRIMARY KEY",
                "column_name": "id",
                "ordinal_position": 1,
            }
        ],
        "foreign_keys": [],
        "checks": [],
        "indexes": [
            {
                "table_schema": "core",
                "table_name": "orders",
                "index_name": "ix_o",
                "is_unique": False,
                "column_name": "id",
                "ordinal_position": 1,
            }
        ],
    }
    manifest = dialect_core.BaseDialect().build_catalog(rows)
    nodes = field(manifest, "nodes")
    return list(nodes.values())[0]


def _from_gen():
    for parent in Path(dialect_core.__file__).resolve().parents:
        if parent.name != "gen":
            continue
        base = parent / "manifest-types"
        flat = base / "manifest_types.py"
        package = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else package if package.is_file() else None
        if path is None:
            continue
        existing = sys.modules.get("manifest_types")
        existing_file = getattr(existing, "__file__", None) if existing is not None else None
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
        return load_module(str(path), "manifest_types")
    return None


def _resolve_types():
    found = _find_loaded()
    if found is not None:
        return found

    # Let the component load its own dependency, then look again.
    node = None
    try:
        node = _catalog_node()
    except Exception:
        node = None
    found = _find_loaded()
    if found is not None:
        return found

    # Derive the classes from the objects the component itself built.
    if node is not None and not isinstance(node, dict):
        try:
            columns = field(node, "columns")
            pk = field(node, "primary_key")
            indexes = field(node, "indexes")
            if columns and pk is not None and indexes:
                def grant(privilege=None, to=None):
                    return types.SimpleNamespace(privilege=privilege, to=list(to or []))

                return types.SimpleNamespace(
                    Node=type(node),
                    Column=type(columns[0]),
                    KeyConstraint=type(pk),
                    Index=type(indexes[0]),
                    Grant=grant,
                )
        except Exception:
            pass

    found = _from_gen()
    if found is not None:
        return found
    raise RuntimeError("manifest-types dependency types could not be located")


@pytest.fixture(scope="module")
def mt():
    return _resolve_types()


MODES = {"pk_orders": "native"}

CREATE_TMP = (
    "CREATE TABLE core.orders__dmt_new (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")"
)
CREATE_NWI = (
    "CREATE TABLE core.orders (\n"
    "  id INTEGER NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0 NOT NULL,\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id)\n"
    ")"
)
REBUILD = [
    CREATE_TMP,
    "INSERT INTO core.orders__dmt_new (id) SELECT id FROM core.orders",
    "DROP TABLE core.orders",
    "ALTER TABLE core.orders__dmt_new RENAME TO orders",
]


def _node(mt, columns, primary_key=None, indexes=None):
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=columns,
        primary_key=primary_key,
        indexes=indexes if indexes is not None else [],
    )


def _new_columns(mt):
    return [
        mt.Column(name="id", type="integer", nullable=False),
        mt.Column(name="amount", type="decimal(10,2)", nullable=False, default="0"),
    ]


@pytest.fixture
def d():
    return dialect_core.BaseDialect()


@pytest.fixture
def o(mt):
    return _node(
        mt,
        [
            mt.Column(name="id", type="integer", nullable=False),
            mt.Column(name="legacy", type="string(10)"),
        ],
    )


@pytest.fixture
def nw(mt):
    return _node(
        mt,
        _new_columns(mt),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
    )


@pytest.fixture
def nwi(mt):
    return _node(
        mt,
        _new_columns(mt),
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        indexes=[mt.Index(name="ix_amount", columns=["amount"])],
    )


def test_rebuild_table(d, o, nw):
    assert d.rebuild_table(o, nw, dict(MODES)) == REBUILD


def test_rebuild_table_with_index(d, o, nwi):
    assert d.rebuild_table(o, nwi, dict(MODES)) == REBUILD + [
        "CREATE INDEX ix_amount ON core.orders (amount)"
    ]


def test_create_table_without_indexes(d, nwi):
    assert d.create_table(nwi, dict(MODES), indexes=False) == [CREATE_NWI]


def test_add_constraint_informational(d, o, mt):
    k = mt.KeyConstraint(name="uq_o", columns=["id"])
    assert d.add_constraint(o, "unique", k, "informational") == [
        "ALTER TABLE core.orders ADD CONSTRAINT uq_o UNIQUE (id) NOT ENFORCED"
    ]


def test_create_index(d, o, mt):
    i = mt.Index(name="ix_o", columns=["id", "legacy"], unique=False)
    assert d.create_index(o, i) == ["CREATE INDEX ix_o ON core.orders (id, legacy)"]


def test_create_unique_index(d, o, mt):
    i = mt.Index(name="ix_o", columns=["id"], unique=True)
    assert d.create_index(o, i) == ["CREATE UNIQUE INDEX ix_o ON core.orders (id)"]


def test_drop_index(d, o):
    assert d.drop_index(o, "ix_o") == ["DROP INDEX core.ix_o"]


def test_grant_per_role(d, o, mt):
    g = mt.Grant(privilege="select", to=["analyst", "bi"])
    assert d.grant(o, g) == [
        "GRANT SELECT ON TABLE core.orders TO analyst",
        "GRANT SELECT ON TABLE core.orders TO bi",
    ]


def test_grant_all(d, o, mt):
    g = mt.Grant(privilege="all", to=["admin"])
    assert d.grant(o, g) == ["GRANT ALL PRIVILEGES ON TABLE core.orders TO admin"]


def test_revoke(d, o, mt):
    g = mt.Grant(privilege="select", to=["bi"])
    assert d.revoke(o, g) == ["REVOKE SELECT ON TABLE core.orders FROM bi"]