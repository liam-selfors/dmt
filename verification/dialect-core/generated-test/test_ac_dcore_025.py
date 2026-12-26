# hotdocs-criterion: sha256:10bd91987ade03902937aeca3bc5c0df024f598cea8afb38239cc8b729ecf69a
import importlib.util
import os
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


def _manifest_types():
    module_name = "manifest_types"
    path = None
    gen = None
    for p in Path(dialect_core.__file__).resolve().parents:
        if p.name == "gen":
            gen = p
            break
    if gen is not None:
        base = gen / "manifest-types"
        flat = base / (module_name + ".py")
        if flat.is_file():
            path = flat
        elif (base / module_name / "__init__.py").is_file():
            path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if path is None:
            return existing
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    if path is None:
        pytest.fail("manifest-types module not found")
    return load_module(str(path), module_name)


def _make_pg():
    class Pg(dialect_core.BaseDialect):
        def fold_identifier(self, name):
            return name.lower()

    return Pg


def _rows():
    tables = []
    columns = []
    for name in ("Orders", "orders", "Customer"):
        tables.append(
            {"table_schema": "shop", "table_name": name, "comment": None}
        )
        columns.append(
            {
                "table_schema": "shop",
                "table_name": name,
                "column_name": "id",
                "ordinal_position": 1,
                "data_type": "INTEGER",
                "is_nullable": "NO",
                "column_default": None,
                "comment": None,
                "is_identity": "NO",
            }
        )
    return {
        "tables": tables,
        "columns": columns,
        "key_constraints": [],
        "foreign_keys": [],
        "checks": [],
        "indexes": [],
    }


def _entity(mt, name, renamed_from=None, foreign_keys=None):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="shop",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(
                name="id",
                type="integer",
                nullable=False,
                default=None,
                identity=False,
                description="",
                classification=None,
                tags=[],
                accepted_values=None,
                meta={},
                renamed_from=None,
            )
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=list(foreign_keys or []),
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=renamed_from,
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt, entities):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(e, "unique_id"): e for e in entities},
    )


EXPECTED_MESSAGE = (
    'tables shop."Orders", shop.orders differ only in case; '
    "dmt can't manage them"
)


def test_ac_dcore_025_case_clash_tables():
    Pg = _make_pg()
    mt = _manifest_types()
    catalog = Pg().build_catalog(_rows())
    nodes = field(catalog, "nodes")

    assert len(nodes) == 3
    assert set(nodes.keys()) == {
        "table.shop.Orders",
        "table.shop.orders",
        "table.shop.customer",
    }

    for uid in ("table.shop.Orders", "table.shop.orders"):
        node = nodes[uid]
        assert field(node, "unique_id") == uid
        meta = field(node, "meta")
        assert meta["case_clash"] == ['shop."Orders"', "shop.orders"]

    customer = nodes["table.shop.customer"]
    assert field(customer, "unique_id") == "table.shop.customer"
    assert "case_clash" not in (field(customer, "meta") or {})

    # A manifest naming only shop.Customer is fine.
    ok = _manifest(mt, [_entity(mt, "Customer")])
    dialect_core.align_names(ok, catalog, Pg())

    # A desired entity whose relation key is the clash group's.
    bad = _manifest(mt, [_entity(mt, "orders")])
    with pytest.raises(ValueError) as exc:
        dialect_core.align_names(bad, catalog, Pg())
    assert str(exc.value) == EXPECTED_MESSAGE

    # An entity renamed from the clashing table.
    renamed = _manifest(mt, [_entity(mt, "order_line", renamed_from="orders")])
    with pytest.raises(ValueError) as exc:
        dialect_core.align_names(renamed, catalog, Pg())
    assert str(exc.value) == EXPECTED_MESSAGE

    # An entity whose foreign key targets an entity shop.ORDERS.
    fk = mt.ForeignKey(
        name="fk_line_orders",
        columns=["id"],
        ref_unique_id="entity.shop.ORDERS",
        referenced_columns=["id"],
        on_delete="no_action",
        on_update="no_action",
        cardinality="many_to_one",
        optional=False,
        enforcement="auto",
    )
    fk_manifest = _manifest(
        mt,
        [_entity(mt, "line", foreign_keys=[fk]), _entity(mt, "ORDERS")],
    )
    with pytest.raises(ValueError) as exc:
        dialect_core.align_names(fk_manifest, catalog, Pg())
    assert str(exc.value) == EXPECTED_MESSAGE