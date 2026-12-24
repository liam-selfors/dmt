# hotdocs-criterion: sha256:c4624b8acb02b314f8e0084f66174a8c327329bbd0789ae453898cdf1ce02f19
import dataclasses
import importlib.util
import sys
import types
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_MT_CACHE = []


def _find_manifest_types_path():
    roots = []
    here = Path(dialect_core.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            roots.append(p)
        cand = p / "gen"
        if cand.is_dir():
            roots.append(cand)
    roots.append(Path.cwd() / "gen")
    for g in roots:
        base = g / "manifest-types"
        flat = base / "manifest_types.py"
        if flat.is_file():
            return flat.resolve()
        pkg = base / "manifest_types" / "__init__.py"
        if pkg.is_file():
            return pkg.resolve()
    return None


def _ns_module():
    def make(defaults):
        def ctor(**kw):
            d = dict(defaults)
            d.update(kw)
            return types.SimpleNamespace(**d)
        return ctor

    return types.SimpleNamespace(
        Node=make({}),
        Column=make({"nullable": True, "default": None, "identity": False,
                     "description": "", "classification": None, "tags": [],
                     "accepted_values": None, "meta": {}, "renamed_from": None,
                     "default_sql": False, "default_printed": None}),
        ForeignKey=make({}),
        Manifest=make({"api": None}),
        new_metadata=lambda: {"dmt_schema_version": 1, "dmt_version": "0",
                              "generated_at": "2026-01-01T00:00:00Z",
                              "invocation_id": "x"},
    )


def _mt():
    if _MT_CACHE:
        return _MT_CACHE[0]
    mod = None
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node") and hasattr(existing, "Manifest"):
        mod = existing
    if mod is None:
        try:
            path = _find_manifest_types_path()
            if path is not None:
                mod = load_module(str(path), "manifest_types")
        except Exception:
            mod = None
    if mod is None:
        mod = _ns_module()
    _MT_CACHE.append(mod)
    return mod


def _norm(value):
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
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


def _column(name, type_, description=""):
    mt = _mt()
    return mt.Column(
        name=name, type=type_, nullable=True, default=None, identity=False,
        description=description, classification=None, tags=[],
        accepted_values=None, meta={}, renamed_from=None,
    )


def _customer():
    mt = _mt()
    return mt.Node(
        unique_id="entity.shop.customer", resource_type="entity", package="shop",
        name="customer", database=None, schema="core", source_name=None,
        description="", subject_area=None, tags=[], owner=None, meta={},
        columns=[_column("id", "bigint")],
        primary_key=None, unique_keys=[], foreign_keys=[], checks=[], indexes=[],
        physical={}, grants=[], renamed_from=None,
        original_file_path="models/customer.yml",
    )


def _orders(foreign_keys=None, amount_description=""):
    mt = _mt()
    return mt.Node(
        unique_id="entity.shop.orders", resource_type="entity", package="shop",
        name="orders", database=None, schema="core", source_name=None,
        description="", subject_area=None, tags=[], owner=None, meta={},
        columns=[
            _column("customer_id", "bigint"),
            _column("amount", "decimal(12,2)", description=amount_description),
        ],
        primary_key=None, unique_keys=[], foreign_keys=list(foreign_keys or []),
        checks=[], indexes=[], physical={}, grants=[], renamed_from=None,
        original_file_path="models/orders.yml",
    )


def _fk(name="fk_o_c", on_delete="set_null", on_update="cascade", enforcement="auto"):
    mt = _mt()
    return mt.ForeignKey(
        name=name, columns=["customer_id"], ref_unique_id="entity.shop.customer",
        referenced_columns=["id"], on_delete=on_delete, on_update=on_update,
        cardinality="many_to_one", optional=False, enforcement=enforcement,
    )


def _manifest():
    mt = _mt()
    customer = _customer()
    orders = _orders()
    return mt.Manifest(
        metadata=mt.new_metadata(), project_name="shop", target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer, "entity.shop.orders": orders},
    )


def _bound(dialect):
    result = dialect.bind(_manifest())
    assert result is dialect
    return dialect


def test_capabilities_defaults():
    caps = dialect_core.Capabilities()
    for key, expected in CAPS_DOC.items():
        assert _norm(field(caps, key)) == expected, key
    d = _bound(dialect_core.BaseDialect())
    assert d.capabilities == dialect_core.Capabilities()


def test_foreign_key_body_modes_and_actions():
    d = _bound(dialect_core.BaseDialect())
    fk = _fk()
    fk0 = _fk(on_delete="no_action", on_update="no_action")
    plain = "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    assert d.constraint_body("foreign_key", fk, mode="native") == (
        plain + " ON DELETE SET NULL ON UPDATE CASCADE"
    )
    assert d.constraint_body("foreign_key", fk, mode="informational") == plain
    assert d.constraint_body("foreign_key", fk0) == plain


def test_foreign_key_body_without_fk_actions():
    no_actions = dataclasses.replace(dialect_core.Capabilities(), fk_actions=False)

    class NoActions(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return no_actions

        @capabilities.setter
        def capabilities(self, value):
            pass

    d = _bound(NoActions())
    assert d.constraint_body("foreign_key", _fk(), mode="native") == (
        "FOREIGN KEY (customer_id) REFERENCES core.customer (id)"
    )


def test_comment_column_empty_and_set():
    d = _bound(dialect_core.BaseDialect())
    n1 = _orders(amount_description="")
    c1 = [c for c in n1.columns if c.name == "amount"][0]
    assert list(d.comment_column(n1, c1)) == []
    n2 = _orders(amount_description="Net")
    c2 = [c for c in n2.columns if c.name == "amount"][0]
    assert list(d.comment_column(n2, c2)) == [
        "COMMENT ON COLUMN core.orders.amount IS 'Net'"
    ]


def test_resolve_enforcement_strict_defaults_false():
    base = dialect_core.Capabilities()
    modes = {k: list(v) for k, v in dict(field(base, "modes")).items()}
    modes["foreign_key"] = ["informational"]
    caps = dataclasses.replace(base, modes=modes)
    node = _orders(foreign_keys=[_fk(name="fk_b", enforcement="native")])
    result = dialect_core.resolve_enforcement(node, caps)
    errors = list(field(result, "errors"))
    assert len(errors) == 1, errors