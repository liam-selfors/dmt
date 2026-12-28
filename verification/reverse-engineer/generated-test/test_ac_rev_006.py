# hotdocs-criterion: sha256:ccf4461272313fd5ff9f30baa7bbed1d03b17a8c61e5ed1367ee8b8d569b37c1
"""AC-REV-006: every file produced by to_model_files validates with
model-schema's validate with no issues."""

import importlib.util
import sys
from pathlib import Path

import yaml

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def _build_catalog(mt):
    customer_id = "table.dev.public.customer"
    orders_id = "table.dev.public.orders"

    customer = mt.Node(
        unique_id=customer_id,
        resource_type="table",
        package=None,
        name="customer",
        database="dev",
        schema="public",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="email", type="string", nullable=False),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_customer", columns=["customer_id"], enforcement="auto"
        ),
        unique_keys=[
            mt.KeyConstraint(
                name="uq_customer_email", columns=["email"], enforcement="auto"
            )
        ],
        original_file_path=None,
    )

    orders = mt.Node(
        unique_id=orders_id,
        resource_type="table",
        package=None,
        name="orders",
        database="dev",
        schema="public",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="order_id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="amount", type="integer", nullable=True),
        ],
        primary_key=mt.KeyConstraint(
            name="pk_orders", columns=["order_id"], enforcement="auto"
        ),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_orders_customer",
                columns=["customer_id"],
                ref_unique_id=customer_id,
                referenced_columns=["customer_id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
        checks=[
            mt.Check(name="ck_orders_1", expression="amount >= 0", enforcement="auto")
        ],
        indexes=[
            mt.Index(
                name="ix_orders_customer_id", columns=["customer_id"], unique=False
            )
        ],
        original_file_path=None,
    )

    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer_id: customer, orders_id: orders},
    )


def test_ac_rev_006_every_file_validates():
    mt = _load_dep("manifest-types")
    model_schema = _load_dep("model-schema")
    repo_root = str(_gen_dir().parent)

    catalog = _build_catalog(mt)
    files = reverse_engineer.to_model_files(catalog, repo_root=repo_root)

    assert isinstance(files, dict)
    assert len(files) == 2, sorted(files)

    for rel_path, text in files.items():
        assert isinstance(text, str), rel_path
        data = yaml.safe_load(text)
        issues = model_schema.validate(data)
        rendered = [
            (field(i, "pointer"), field(i, "message")) for i in list(issues)
        ]
        assert list(issues) == [], (rel_path, rendered, text)