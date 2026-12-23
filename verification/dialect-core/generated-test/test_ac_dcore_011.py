# hotdocs-criterion: sha256:b94f64631b829627cfab0d23d730c106720b790325f21288b1e0e3adb745ada2
import copy
import dataclasses
import importlib.util
import sys
import types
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
# Local stand-ins with the documented manifest-types shapes, used only when
# the real manifest-types module cannot be located.
# ---------------------------------------------------------------------------

@dataclass
class _Column:
    name: Optional[str] = None
    type: Optional[str] = None
    nullable: bool = True
    default: Any = None
    identity: bool = False
    description: str = ""
    classification: Optional[str] = None
    tags: list = dc_field(default_factory=list)
    accepted_values: Any = None
    meta: dict = dc_field(default_factory=dict)
    renamed_from: Optional[str] = None
    default_sql: bool = False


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
    api: Any = None


def _fallback_mt():
    mod = types.SimpleNamespace()
    mod.Column = _Column
    mod.ForeignKey = _ForeignKey
    mod.Node = _Node
    mod.Manifest = _Manifest
    mod.new_metadata = lambda: {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }
    return mod


def _looks_like_mt(mod):
    return all(hasattr(mod, n) for n in ("Node", "Column", "ForeignKey", "Manifest"))


_MT = None


def get_mt():
    global _MT
    if _MT is not None:
        return _MT
    existing = sys.modules.get("manifest_types")
    if existing is not None and _looks_like_mt(existing):
        _MT = existing
        return _MT
    for value in vars(dialect_core).values():
        if isinstance(value, types.ModuleType) and _looks_like_mt(value):
            _MT = value
            return _MT
    candidates = []
    try:
        for p in Path(dialect_core.__file__).resolve().parents:
            if p.name == "gen":
                candidates.append(p / "manifest-types")
                break
    except Exception:
        pass
    candidates.append(Path.cwd() / "gen" / "manifest-types")
    for base in candidates:
        for path in (base / "manifest_types.py", base / "manifest_types" / "__init__.py"):
            if path.is_file():
                try:
                    mod = load_module(str(path), "manifest_types")
                    if _looks_like_mt(mod):
                        _MT = mod
                        return _MT
                except Exception:
                    pass
    _MT = _fallback_mt()
    return _MT


def plain(value):
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    return value


CAPS_DOC = {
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


def make_fk(name="fk_o_c", on_delete="set_null", on_update="cascade", enforcement="auto"):
    mt = get_mt()
    return mt.ForeignKey(
        name=name,
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
        on_delete=on_delete,
        on_update=on_update,
        enforcement=enforcement,
    )


def make_customer():
    mt = get_mt()
    return mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        original_file_path="models/customer.yml",
    )


def make_orders(columns=None, foreign_keys=None, description=""):
    mt = get_mt()
    if columns is None:
        columns = [mt.Column(name="customer_id", type="bigint")]
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        description=description,
        columns=columns,
        foreign_keys=foreign_keys if foreign_keys is not None else [],
        original_file_path="models/orders.yml",
    )


def make_manifest():
    mt = get_mt()
    customer = make_customer()
    orders = make_orders()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def bound_dialect(cls=None):
    cls = cls or dialect_core.BaseDialect
    d = cls()
    bound = d.bind(make_manifest())
    return bound if bound is not None else d


def test_capabilities_defaults_match_document():
    caps = dialect_core.Capabilities()
    for key, expected in CAPS_DOC.items():
        assert plain(field(caps, key)) == expected, key
    for key in ("fk_actions", "transactional_ddl", "indexes", "identity", "comments",
                "grants", "rename_column", "rename_table", "alter_type",
                "constraint_names", "drop_constraint"):
        assert field(caps, key) is True, key
    assert field(caps, "index_blocks_alter") is False
    assert field(caps, "max_identifier_length") == 63
    assert field(caps, "dialect") == "ansi"
    d = bound_dialect()
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_body_actions_and_modes():
    d = bound_dialect()
    fk = make_fk()
    fk0 = make_fk(on_delete="no_action", on_update="no_action")
    plain_body = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    assert d.constraint_body("foreign_key", fk, "native") == (
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id) "
        "ON DELETE SET NULL ON UPDATE CASCADE"
    )
    assert d.constraint_body("foreign_key", fk, "informational") == plain_body
    assert d.constraint_body("foreign_key", fk0) == plain_body


def test_foreign_key_body_without_fk_actions_capability():
    no_actions = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActionsDialect(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return no_actions

        @capabilities.setter
        def capabilities(self, value):
            pass

    d = bound_dialect(NoActionsDialect)
    assert d.constraint_body("foreign_key", make_fk(), "native") == (
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    )


def test_comment_column_empty_and_described():
    mt = get_mt()
    d = bound_dialect()
    amount_empty = mt.Column(name="amount", type="bigint", description="")
    node = make_orders(columns=[mt.Column(name="customer_id", type="bigint"), amount_empty])
    assert list(d.comment_column(node, amount_empty)) == []

    amount_net = mt.Column(name="amount", type="bigint", description="Net")
    node2 = make_orders(columns=[mt.Column(name="customer_id", type="bigint"), amount_net])
    assert list(d.comment_column(node2, amount_net)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    base = dialect_core.Capabilities()
    modes = copy.deepcopy(plain(field(base, "modes")))
    modes["foreign_key"] = ["informational"]
    caps = dataclasses.replace(base, modes=modes)
    node = make_orders(foreign_keys=[make_fk(name="fk_b", enforcement="native")])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors