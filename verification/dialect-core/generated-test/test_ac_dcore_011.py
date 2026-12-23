# hotdocs-criterion: sha256:e5aa398790e333dd11344d600b8bb2e32e2240251843d07e2a0d44d2e15efcb6
import dataclasses
import importlib.util
import sys
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Optional

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Fallback shapes matching manifest-types' documented dataclasses, used only
# when the real module cannot be located.
# ---------------------------------------------------------------------------

@dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Any = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Any = None


@dataclass
class _ForeignKey:
    name: Optional[str] = None
    columns: list = dc_field(default_factory=list)
    ref_unique_id: Optional[str] = None
    referenced_columns: list = dc_field(default_factory=list)
    on_delete: str = "no_action"
    on_update: str = "no_action"
    cardinality: str = "many_to_one"
    optional: bool = False
    enforcement: str = "auto"


@dataclass
class _Node:
    unique_id: Optional[str] = None
    resource_type: Optional[str] = None
    package: Optional[str] = None
    name: Optional[str] = None
    database: Optional[str] = None
    schema: Optional[str] = None
    source_name: Optional[str] = None
    description: str = ""
    subject_area: Any = None
    tags: list = dc_field(default_factory=list)
    owner: Any = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Any = None
    original_file_path: Optional[str] = None


@dataclass
class _Manifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)


class _Fallback:
    Column = _Column
    ForeignKey = _ForeignKey
    Node = _Node
    Manifest = _Manifest


def _candidate_gen_dirs():
    dirs = []
    try:
        for p in Path(dialect_core.__file__).resolve().parents:
            if p.name == "gen":
                dirs.append(p)
            dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in [Path.cwd()] + list(Path.cwd().parents):
            dirs.append(p / "gen")
    except Exception:
        pass
    return dirs


_MT = None


def _mt():
    global _MT
    if _MT is not None:
        return _MT
    for gen in _candidate_gen_dirs():
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else pkg
        if not path.is_file():
            continue
        try:
            existing = sys.modules.get("manifest_types")
            if existing is not None and getattr(existing, "__file__", None):
                if Path(existing.__file__).resolve() == path.resolve():
                    _MT = existing
                    return _MT
            mod = load_module(path, "manifest_types")
            if all(hasattr(mod, n) for n in ("Column", "ForeignKey", "Node", "Manifest")):
                _MT = mod
                return _MT
        except Exception:
            continue
    _MT = _Fallback
    return _MT


EXPECTED_CAPS = {
    "dialect": "ansi",
    "modes": {"primary_key": ["native"], "unique": ["native"],
              "foreign_key": ["native"], "check": ["native"]},
    "defaults": {"primary_key": "native", "unique": "native",
                 "foreign_key": "native", "check": "native"},
    "inline": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
    "alter_add": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
    "fk_actions": True, "transactional_ddl": True, "indexes": True,
    "identity": True, "comments": True, "grants": True, "rename_column": True,
    "rename_table": True, "alter_type": True, "constraint_names": True,
    "drop_constraint": True, "index_blocks_alter": False, "not_valid": False,
    "max_identifier_length": 63,
}


def _plain(value):
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _customer():
    mt = _mt()
    return mt.Node(
        unique_id="entity.shop.customer", resource_type="entity", package="shop",
        name="customer", database=None, schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        original_file_path="models/customer.yml",
    )


def _orders(columns=None, foreign_keys=None, description=""):
    mt = _mt()
    if columns is None:
        columns = [mt.Column(name="customer_id", type="bigint")]
    return mt.Node(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", database=None, schema="core", description=description,
        columns=columns, foreign_keys=list(foreign_keys or []),
        original_file_path="models/orders.yml",
    )


def _manifest():
    mt = _mt()
    return mt.Manifest(
        metadata={"dmt_schema_version": 1, "dmt_version": "0.0.0",
                  "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"},
        project_name="shop", target_name="dev", adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": _customer(), "entity.shop.orders": _orders()},
    )


def _fk(on_delete="set_null", on_update="cascade", name="fk_o_c", enforcement="auto"):
    mt = _mt()
    return mt.ForeignKey(
        name=name, columns=["customer_id"], ref_unique_id="entity.shop.customer",
        referenced_columns=["id"], on_delete=on_delete, on_update=on_update,
        enforcement=enforcement,
    )


PLAIN = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"


def test_capabilities_defaults():
    caps = dialect_core.Capabilities()
    for key, expected in EXPECTED_CAPS.items():
        assert _plain(field(caps, key)) == expected, key
    d = dialect_core.BaseDialect().bind(_manifest())
    assert d.capabilities == dialect_core.Capabilities()


def test_constraint_body_foreign_key():
    d = dialect_core.BaseDialect()
    assert d.bind(_manifest()) is d
    fk = _fk()
    fk0 = _fk("no_action", "no_action")
    assert d.constraint_body("foreign_key", fk, mode="native") == (
        PLAIN + " ON DELETE SET NULL ON UPDATE CASCADE")
    assert d.constraint_body("foreign_key", fk, mode="informational") == PLAIN
    assert d.constraint_body("foreign_key", fk0) == PLAIN


def test_subclass_without_fk_actions():
    no_actions = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActions(dialect_core.BaseDialect):
        capabilities = no_actions

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.capabilities = no_actions

    d = NoActions().bind(_manifest())
    assert d.constraint_body("foreign_key", _fk(), mode="native") == PLAIN


def test_comment_column():
    mt = _mt()
    d = dialect_core.BaseDialect().bind(_manifest())
    empty = mt.Column(name="amount", type="decimal(18,2)", description="")
    node = _orders(columns=[empty], description="")
    assert list(d.comment_column(node, empty)) == []
    net = mt.Column(name="amount", type="decimal(18,2)", description="Net")
    node2 = _orders(columns=[net], description="")
    assert list(d.comment_column(node2, net)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"]


def test_resolve_enforcement_strict_defaults_false():
    base = dialect_core.Capabilities()
    modes = {k: list(v) for k, v in _plain(field(base, "modes")).items()}
    modes["foreign_key"] = ["informational"]
    caps = dataclasses.replace(base, modes=modes)
    node = _orders(foreign_keys=[_fk("no_action", "no_action", name="fk_b",
                                     enforcement="native")])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors