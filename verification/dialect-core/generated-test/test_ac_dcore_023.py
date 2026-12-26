# hotdocs-criterion: sha256:9db4dffd8b36961d573835b1bce0f0f91970fab58290ca3e14f1641d273bbeb1
"""AC-DCORE-023: BaseDialect.fold_identifier and with_stored_names (R-DCORE-015)."""

import importlib.util
import os
import sys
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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _manifest_types():
    path, module_name = _dependency_path("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _node(mt, unique_id, name, schema="shop"):
    return mt.Node(
        unique_id=unique_id,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema=schema,
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[
            mt.Column(name="customer_id", type="bigint", nullable=False),
        ],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt, nodes):
    return mt.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "test",
        },
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def _fk(mt, ref_unique_id):
    return mt.ForeignKey(
        name="fk_orders_customer",
        columns=["customer_id"],
        ref_unique_id=ref_unique_id,
        referenced_columns=["customer_id"],
        on_delete="no_action",
        on_update="no_action",
        cardinality="many_to_one",
        optional=False,
        enforcement="auto",
    )


def _setup():
    mt = _manifest_types()
    customer = _node(mt, "entity.shop.Customer", "Customer")
    m = _manifest(mt, [customer])
    d = dialect_core.BaseDialect()
    bound = d.bind(m)
    assert bound is d
    q = d.with_stored_names({"Customer", "Email"})
    return mt, m, d, q, customer


def test_fold_identifier_base_returns_name_unchanged():
    _, _, d, _, _ = _setup()
    assert d.fold_identifier("Customer") == "Customer"


def test_with_stored_names_returns_same_class():
    _, _, d, q, _ = _setup()
    assert type(q) is dialect_core.BaseDialect
    assert q is not d


def test_stored_names_quoted_others_rendered_as_original():
    _, _, d, q, _ = _setup()
    assert q.quote_identifier("Customer") == '"Customer"'
    assert q.quote_identifier("customer") == "customer"
    assert q.quote_identifier("select") == '"select"'


def test_original_dialect_unchanged():
    _, _, d, q, _ = _setup()
    assert d.quote_identifier("Customer") == "Customer"
    assert d.quote_identifier("customer") == "customer"
    assert d.quote_identifier("select") == '"select"'


def test_relation_quotes_stored_name():
    _, _, d, q, customer = _setup()
    assert q.relation(customer) == 'shop."Customer"'
    assert d.relation(customer) == "shop.Customer"


def test_copy_keeps_bound_manifest():
    mt, m, d, q, _ = _setup()
    # q resolves foreign keys against the manifest d was bound to.
    body = q.constraint_body("foreign_key", _fk(mt, "entity.shop.Customer"))
    assert body == (
        'FOREIGN KEY (customer_id) REFERENCES shop."Customer" (customer_id)'
    )
    # A node added to m after the copy is visible to q: it is bound to m itself.
    email = _node(mt, "entity.shop.Email", "Email")
    m.nodes["entity.shop.Email"] = email
    body2 = q.constraint_body("foreign_key", _fk(mt, "entity.shop.Email"))
    assert body2 == (
        'FOREIGN KEY (customer_id) REFERENCES shop."Email" (customer_id)'
    )
    # The original renders the same reference unquoted.
    body3 = d.constraint_body("foreign_key", _fk(mt, "entity.shop.Customer"))
    assert body3 == (
        "FOREIGN KEY (customer_id) REFERENCES shop.Customer (customer_id)"
    )