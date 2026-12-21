# hotdocs-criterion: sha256:711237b77e82842b62506f2066054490587e8043138d3c8e2a8122c3dbf21e2a
"""AC-DCORE-006: create_table renders constraint items in order
(primary key, unique keys, checks incl. accepted-value checks, foreign keys)
with mode suffixes, followed by the table comment; foreign_keys=False omits
the foreign key item."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _has_types(module):
    return all(
        hasattr(module, n)
        for n in ("Node", "Column", "KeyConstraint", "ForeignKey", "Manifest")
    )


def _candidate_roots():
    roots = []
    try:
        here = Path(dialect_core.__file__).resolve()
        roots.extend(here.parents)
    except Exception:
        pass
    try:
        cwd = Path.cwd().resolve()
        roots.append(cwd)
        roots.extend(cwd.parents)
    except Exception:
        pass
    try:
        roots.extend(Path(__file__).resolve().parents)
    except Exception:
        pass
    return roots


def _find_manifest_types_path():
    for p in _candidate_roots():
        bases = []
        if p.name == "gen":
            bases.append(p / "manifest-types")
        bases.append(p / "gen" / "manifest-types")
        for base in bases:
            flat = base / "manifest_types.py"
            if flat.is_file():
                return flat
            pkg = base / "manifest_types" / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and _has_types(existing):
        return existing
    path = _find_manifest_types_path()
    if path is not None:
        module = load_module(str(path), "manifest_types")
        if _has_types(module):
            return module
    # Last-resort stand-in: plain attribute objects built by keyword.
    def maker(**kw):
        return SimpleNamespace(**kw)

    return SimpleNamespace(
        Node=maker,
        Column=maker,
        KeyConstraint=maker,
        ForeignKey=maker,
        Manifest=maker,
    )


def _column(mt, name, type_, *, nullable=True, default=None, identity=False,
            accepted_values=None):
    return mt.Column(
        name=name,
        type=type_,
        nullable=nullable,
        default=default,
        identity=identity,
        description="",
        classification=None,
        tags=[],
        accepted_values=accepted_values,
        meta={},
        renamed_from=None,
    )


def _node(mt, unique_id, name, columns, *, description="", primary_key=None,
          foreign_keys=None):
    return mt.Node(
        unique_id=unique_id,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description=description,
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=primary_key,
        unique_keys=[],
        foreign_keys=foreign_keys if foreign_keys is not None else [],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


@pytest.fixture
def setup():
    mt = _manifest_types()

    customer = _node(
        mt,
        "entity.shop.customer",
        "customer",
        [_column(mt, "id", "bigint")],
    )

    orders = _node(
        mt,
        "entity.shop.orders",
        "orders",
        [
            _column(mt, "id", "bigint", nullable=False, identity=True),
            _column(mt, "customer_id", "bigint", nullable=False),
            _column(mt, "amount", "decimal(10,2)", default="0"),
            _column(mt, "status", "string(10)", accepted_values=["new"]),
        ],
        description="Orders",
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["id"], enforcement="auto"
        ),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id="entity.shop.customer",
                referenced_columns=["id"],
                on_delete="cascade",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
    )

    manifest = mt.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.1.0a1",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "00000000-0000-0000-0000-000000000000",
        },
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.customer": customer,
            "entity.shop.orders": orders,
        },
    )

    dialect = dialect_core.BaseDialect()
    bound = dialect.bind(manifest)
    assert bound is dialect

    modes = {
        "pk_orders": "native",
        "fk_orders_customer": "native",
        "ck_orders_status_values": "informational",
    }
    return dialect, orders, modes


EXPECTED_WITH_FK = (
    "CREATE TABLE core.orders (\n"
    "  id BIGINT GENERATED BY DEFAULT AS IDENTITY NOT NULL,\n"
    "  customer_id BIGINT NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0,\n"
    "  status VARCHAR(10),\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id),\n"
    "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new')) NOT ENFORCED,\n"
    "  CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES core.customer (id) ON DELETE CASCADE\n"
    ")"
)

EXPECTED_WITHOUT_FK = (
    "CREATE TABLE core.orders (\n"
    "  id BIGINT GENERATED BY DEFAULT AS IDENTITY NOT NULL,\n"
    "  customer_id BIGINT NOT NULL,\n"
    "  amount DECIMAL(10,2) DEFAULT 0,\n"
    "  status VARCHAR(10),\n"
    "  CONSTRAINT pk_orders PRIMARY KEY (id),\n"
    "  CONSTRAINT ck_orders_status_values CHECK (status IN ('new')) NOT ENFORCED\n"
    ")"
)


def test_create_table_constraint_order_and_comment(setup):
    dialect, orders, modes = setup
    statements = list(dialect.create_table(orders, modes))
    assert len(statements) >= 2
    assert statements[0] == EXPECTED_WITH_FK
    assert statements[1] == "COMMENT ON TABLE core.orders IS 'Orders'"


def test_create_table_without_foreign_keys_omits_fk_item(setup):
    dialect, orders, modes = setup
    statements = list(dialect.create_table(orders, modes, foreign_keys=False))
    assert len(statements) >= 1
    first = statements[0]
    assert "fk_orders_customer" not in first
    assert "FOREIGN KEY" not in first
    assert first == EXPECTED_WITHOUT_FK