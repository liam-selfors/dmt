# hotdocs-criterion: sha256:0a71e40e1ffcbe007eb337bcb810f2573aa14045bab1d4e3d1b9505cebdefa48
import dataclasses
import importlib.util
import sys
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from typing import Any, Optional

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


# Local stand-ins with exactly the documented fields of manifest-types,
# used only when the real module cannot be located.
@dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Optional[str] = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Optional[list] = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Optional[str] = None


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
    subject_area: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    owner: Optional[str] = None
    meta: dict = dc_field(default_factory=dict)
    columns: list = dc_field(default_factory=list)
    primary_key: Any = None
    unique_keys: list = dc_field(default_factory=list)
    foreign_keys: list = dc_field(default_factory=list)
    checks: list = dc_field(default_factory=list)
    indexes: list = dc_field(default_factory=list)
    physical: dict = dc_field(default_factory=dict)
    grants: list = dc_field(default_factory=list)
    renamed_from: Optional[str] = None
    original_file_path: Optional[str] = None


@dataclass
class _Manifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: Optional[str] = None
    target_name: Optional[str] = None
    adapter_type: Optional[str] = None
    defaults: dict = dc_field(default_factory=dict)
    nodes: dict = dc_field(default_factory=dict)


class _LocalTypes:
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
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in [Path.cwd()] + list(Path.cwd().parents):
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    return dirs


_MT = None


def mt():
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
        existing = sys.modules.get("manifest_types")
        try:
            if existing is not None and getattr(existing, "__file__", None) and \
                    Path(existing.__file__).resolve() == path.resolve():
                _MT = existing
                return _MT
        except OSError:
            pass
        try:
            module = load_module(path, "manifest_types")
            if all(hasattr(module, n) for n in ("Column", "ForeignKey", "Node", "Manifest")):
                _MT = module
                return _MT
        except Exception:
            continue
    _MT = _LocalTypes
    return _MT


def _norm(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _norm(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    return value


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


def _metadata():
    return {"dmt_schema_version": 1, "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z", "invocation_id": "x"}


def _fk(on_delete, on_update, name="fk_o_c", enforcement="auto"):
    return mt().ForeignKey(
        name=name,
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
        on_delete=on_delete,
        on_update=on_update,
        enforcement=enforcement,
    )


def _customer():
    m = mt()
    return m.Node(
        unique_id="entity.shop.customer", resource_type="entity", package="shop",
        name="customer", schema="core",
        columns=[m.Column(name="id", type="bigint", nullable=False)],
        original_file_path="models/customer.yml",
    )


def _orders(foreign_keys=None, amount_description=""):
    m = mt()
    return m.Node(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", schema="core", description="",
        columns=[
            m.Column(name="customer_id", type="bigint"),
            m.Column(name="amount", type="decimal(18,2)", description=amount_description),
        ],
        foreign_keys=list(foreign_keys or []),
        original_file_path="models/orders.yml",
    )


def _manifest():
    customer = _customer()
    orders = _orders()
    return mt().Manifest(
        metadata=_metadata(), project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def _bound(dialect):
    result = dialect.bind(_manifest())
    assert result is dialect
    return dialect


FULL = ("FOREIGN KEY (customer_id) REFERENCES core.customer (id) "
        "ON DELETE SET NULL ON UPDATE CASCADE")
PLAIN = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"


def test_capabilities_defaults_match_document():
    caps = dialect_core.Capabilities()
    for key, expected in EXPECTED_CAPS.items():
        assert _norm(field(caps, key)) == expected, key
    assert field(caps, "dialect") == "ansi"
    for key in ("fk_actions", "transactional_ddl", "indexes", "identity", "comments",
                "grants", "rename_column", "rename_table", "alter_type",
                "constraint_names", "drop_constraint"):
        assert field(caps, key) is True, key
    assert field(caps, "index_blocks_alter") is False
    assert field(caps, "max_identifier_length") == 63
    d = _bound(dialect_core.BaseDialect())
    assert d.capabilities == dialect_core.Capabilities()


def test_constraint_body_foreign_key_modes_and_actions():
    d = _bound(dialect_core.BaseDialect())
    fk = _fk("set_null", "cascade")
    fk0 = _fk("no_action", "no_action")
    assert d.constraint_body("foreign_key", fk, mode="native") == FULL
    assert d.constraint_body("foreign_key", fk, mode="informational") == PLAIN
    assert d.constraint_body("foreign_key", fk0) == PLAIN


def test_constraint_body_without_fk_actions_capability():
    no_actions = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActionsDialect(dialect_core.BaseDialect):
        capabilities = no_actions

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            if getattr(self.capabilities, "fk_actions", True):
                try:
                    self.capabilities = no_actions
                except AttributeError:
                    pass

    d = _bound(NoActionsDialect())
    assert field(d.capabilities, "fk_actions") is False
    fk = _fk("set_null", "cascade")
    assert d.constraint_body("foreign_key", fk, mode="native") == PLAIN


def test_comment_column_empty_and_described():
    d = _bound(dialect_core.BaseDialect())
    node = _orders(amount_description="")
    amount = next(c for c in node.columns if c.name == "amount")
    assert list(d.comment_column(node, amount)) == []
    node2 = _orders(amount_description="Net")
    amount2 = next(c for c in node2.columns if c.name == "amount")
    assert list(d.comment_column(node2, amount2)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    base = dialect_core.Capabilities()
    modes = {k: list(v) for k, v in dict(field(base, "modes")).items()}
    modes["foreign_key"] = ["informational"]
    caps = dataclasses.replace(base, modes=modes)
    node = _orders(foreign_keys=[_fk("no_action", "no_action", name="fk_b",
                                     enforcement="native")])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors