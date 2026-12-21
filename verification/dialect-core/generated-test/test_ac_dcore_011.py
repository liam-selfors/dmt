# hotdocs-criterion: sha256:309d41a9347f2ac19cb7136e192bd7a06fbdde14898953e4bf248dc257c4f7ec
"""AC-DCORE-011: BaseDialect capabilities, foreign key bodies, column comments
and resolve_enforcement's strict default (R-DCORE-005)."""

import copy
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(dialect_core.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve() / "x")
    for start in starts:
        for parent in start.parents:
            if parent.name == "gen" and parent not in seen:
                seen.append(parent)
            g = parent / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


_MT_CACHE = []


def _manifest_types():
    if _MT_CACHE:
        return _MT_CACHE[0]
    mod = None
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node"):
        mod = existing
    if mod is None:
        for gen in _candidate_gen_dirs():
            base = gen / "manifest-types"
            flat = base / "manifest_types.py"
            pkg = base / "manifest_types" / "__init__.py"
            path = flat if flat.is_file() else pkg
            if path.is_file():
                try:
                    mod = load_module(str(path), "manifest_types")
                    break
                except Exception:
                    mod = None
    _MT_CACHE.append(mod)
    return mod


CAPABILITIES_DOC = {
    "dialect": "ansi",
    "modes": {
        "primary_key": ["native"],
        "unique": ["native"],
        "foreign_key": ["native"],
        "check": ["native"],
    },
    "defaults": {
        "primary_key": "native",
        "unique": "native",
        "foreign_key": "native",
        "check": "native",
    },
    "inline": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
    "alter_add": {
        "primary_key": True,
        "unique": True,
        "foreign_key": True,
        "check": True,
    },
    "fk_actions": True,
    "transactional_ddl": True,
    "indexes": True,
    "identity": True,
    "comments": True,
    "grants": True,
    "rename_column": True,
    "rename_table": True,
    "alter_type": True,
    "constraint_names": True,
    "drop_constraint": True,
    "index_blocks_alter": False,
    "not_valid": False,
    "max_identifier_length": 63,
}


def _fk(name="fk_o_c", on_delete="set_null", on_update="cascade", enforcement="auto"):
    kwargs = dict(
        name=name,
        columns=["customer_id"],
        ref_unique_id="entity.shop.customer",
        referenced_columns=["id"],
        on_delete=on_delete,
        on_update=on_update,
        cardinality="many_to_one",
        optional=False,
        enforcement=enforcement,
    )
    mt = _manifest_types()
    if mt is not None:
        return mt.ForeignKey(**kwargs)
    return SimpleNamespace(**kwargs)


def _column(name, type_="bigint", description=""):
    kwargs = dict(
        name=name,
        type=type_,
        nullable=True,
        default=None,
        identity=False,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )
    mt = _manifest_types()
    if mt is not None:
        return mt.Column(**kwargs)
    return SimpleNamespace(**kwargs)


def _node(unique_id, name, columns, foreign_keys=None):
    kwargs = dict(
        unique_id=unique_id,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=list(foreign_keys or []),
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )
    mt = _manifest_types()
    if mt is not None:
        return mt.Node(**kwargs)
    return SimpleNamespace(**kwargs)


def _customer():
    return _node("entity.shop.customer", "customer", [_column("id")])


def _orders(foreign_keys=None, amount_description=""):
    return _node(
        "entity.shop.orders",
        "orders",
        [
            _column("customer_id"),
            _column("amount", "decimal(18,2)", amount_description),
        ],
        foreign_keys,
    )


def _manifest():
    customer = _customer()
    orders = _orders([_fk()])
    mt = _manifest_types()
    metadata = {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "x",
    }
    if mt is not None:
        try:
            metadata = mt.new_metadata()
        except Exception:
            pass
    kwargs = dict(
        metadata=metadata,
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )
    if mt is not None:
        return mt.Manifest(**kwargs)
    return SimpleNamespace(**kwargs)


BARE = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
WITH_ACTIONS = BARE + " ON DELETE SET NULL ON UPDATE CASCADE"


def _replace(obj, **changes):
    if dataclasses.is_dataclass(obj):
        return dataclasses.replace(obj, **changes)
    new = copy.copy(obj)
    for k, v in changes.items():
        setattr(new, k, v)
    return new


def test_capabilities_defaults_match_document():
    caps = dialect_core.Capabilities()
    for key, expected in CAPABILITIES_DOC.items():
        assert field(caps, key) == expected, key
    d = dialect_core.BaseDialect()
    d.bind(_manifest())
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_body_modes_and_actions():
    d = dialect_core.BaseDialect()
    bound = d.bind(_manifest())
    assert bound is d
    fk = _fk()
    fk0 = _fk(on_delete="no_action", on_update="no_action")
    assert d.constraint_body("foreign_key", fk, mode="native") == WITH_ACTIONS
    assert d.constraint_body("foreign_key", fk, mode="informational") == BARE
    assert d.constraint_body("foreign_key", fk0) == BARE


def test_subclass_without_fk_actions_omits_actions():
    no_actions = _replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActionsDialect(dialect_core.BaseDialect):
        capabilities = no_actions

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            try:
                self.capabilities = no_actions
            except AttributeError:
                pass

    d = NoActionsDialect()
    d.bind(_manifest())
    assert field(d.capabilities, "fk_actions") is False
    assert d.constraint_body("foreign_key", _fk(), mode="native") == BARE


def test_comment_column_empty_and_described():
    d = dialect_core.BaseDialect()
    d.bind(_manifest())
    node = _orders([_fk()], amount_description="")
    amount = node.columns[1]
    assert list(d.comment_column(node, amount)) == []
    node2 = _orders([_fk()], amount_description="Net")
    amount2 = node2.columns[1]
    assert list(d.comment_column(node2, amount2)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    base = dialect_core.Capabilities()
    modes = copy.deepcopy(field(base, "modes"))
    modes["foreign_key"] = ["informational"]
    caps = _replace(base, modes=modes)
    node = _orders([_fk(name="fk_b", enforcement="native")])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors
    assert "strict_constraints" not in errors[0]