# hotdocs-criterion: sha256:b372f1fae45265bfe9101df71e32b8012c2e8b6bd6952b6771d724d74361aa54
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_PG = []


def _pg_class():
    if not _PG:
        class Pg(dialect_core.BaseDialect):
            def fold_identifier(self, name):
                return name.lower()

        _PG.append(Pg)
    return _PG[0]


def _pg():
    return _pg_class()()


def _column_row(table_name):
    return {
        "table_schema": "shop",
        "table_name": table_name,
        "column_name": "id",
        "ordinal_position": 1,
        "data_type": "INTEGER",
        "is_nullable": "NO",
        "column_default": None,
        "comment": None,
        "is_identity": "NO",
    }


def _rows():
    names = ["Orders", "orders", "Customer"]
    return {
        "tables": [
            {"table_schema": "shop", "table_name": n, "comment": None} for n in names
        ],
        "columns": [_column_row(n) for n in names],
    }


def _catalog():
    return _pg().build_catalog(_rows())


def _types_module(catalog):
    """The manifest-types module whose classes the catalog itself uses."""
    if not isinstance(catalog, dict):
        mod = sys.modules.get(type(catalog).__module__)
        if mod is not None and hasattr(mod, "Node") and hasattr(mod, "ForeignKey"):
            return mod
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _entity(mt, name, *, renamed_from=None, foreign_keys=None):
    col = mt.Column(name="id", type="integer", nullable=False)
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="shop",
        columns=[col],
        foreign_keys=list(foreign_keys or []),
        renamed_from=renamed_from,
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt, entities):
    try:
        metadata = mt.new_metadata()
    except Exception:
        metadata = {
            "dmt_schema_version": 1,
            "dmt_version": "0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "x",
        }
    return mt.Manifest(
        metadata=metadata,
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(e, "unique_id"): e for e in entities},
    )


EXPECTED_MESSAGE = (
    'tables shop."Orders", shop.orders differ only in case; dmt can\'t manage them'
)


def test_build_catalog_keeps_case_clashing_tables_apart():
    catalog = _catalog()
    nodes = field(catalog, "nodes")
    assert len(nodes) == 3
    assert set(nodes.keys()) == {
        "table.shop.Orders",
        "table.shop.orders",
        "table.shop.customer",
    }
    for uid in nodes:
        assert field(nodes[uid], "unique_id") == uid
    for uid in ("table.shop.Orders", "table.shop.orders"):
        meta = field(nodes[uid], "meta")
        assert meta["case_clash"] == ['shop."Orders"', "shop.orders"]
    assert "case_clash" not in (field(nodes["table.shop.customer"], "meta") or {})


def test_align_names_unclashed_entity_ok():
    catalog = _catalog()
    mt = _types_module(catalog)
    manifest = _manifest(mt, [_entity(mt, "Customer")])
    dialect_core.align_names(manifest, catalog, _pg())


def test_align_names_clashing_entity_raises():
    catalog = _catalog()
    mt = _types_module(catalog)
    manifest = _manifest(mt, [_entity(mt, "orders")])
    with pytest.raises(ValueError) as excinfo:
        dialect_core.align_names(manifest, catalog, _pg())
    assert str(excinfo.value) == EXPECTED_MESSAGE


def test_align_names_clashing_renamed_from_raises():
    catalog = _catalog()
    mt = _types_module(catalog)
    manifest = _manifest(mt, [_entity(mt, "order_line", renamed_from="orders")])
    with pytest.raises(ValueError) as excinfo:
        dialect_core.align_names(manifest, catalog, _pg())
    assert str(excinfo.value) == EXPECTED_MESSAGE


def test_align_names_clashing_foreign_key_target_raises():
    catalog = _catalog()
    mt = _types_module(catalog)
    target = _entity(mt, "ORDERS")
    fk = mt.ForeignKey(
        name="fk_order_line_orders",
        columns=["id"],
        ref_unique_id="entity.shop.ORDERS",
        referenced_columns=["id"],
        on_delete="no_action",
        on_update="no_action",
        cardinality="many_to_one",
        optional=False,
        enforcement="auto",
    )
    child = _entity(mt, "order_line", foreign_keys=[fk])
    manifest = _manifest(mt, [child, target])
    with pytest.raises(ValueError) as excinfo:
        dialect_core.align_names(manifest, catalog, _pg())
    assert str(excinfo.value) == EXPECTED_MESSAGE