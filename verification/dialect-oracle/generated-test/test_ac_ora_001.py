# hotdocs-criterion: sha256:51b3888fa743cd69e8b0b79c6645d749a5c771a23bc29b33df2e25444b78a144
"""AC-ORA-001: dialect() resolves all four constraint kinds on `auto` to
native, and its capabilities declare transactional_ddl false (R-ORA-001)."""

import importlib.util
import os
import sys
from pathlib import Path

import dialect_oracle


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(
        p for p in Path(dialect_oracle.__file__).resolve().parents if p.name == "gen"
    )


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _node(mt):
    columns = [
        mt.Column(name="id", type="integer", nullable=False),
        mt.Column(name="code", type="string(10)", nullable=False),
        mt.Column(name="parent_id", type="integer", nullable=True),
        mt.Column(name="amount", type="decimal(10,2)", nullable=True),
    ]
    return mt.Node(
        unique_id="entity.shop.items",
        resource_type="entity",
        package="shop",
        name="items",
        database=None,
        schema="core",
        columns=columns,
        primary_key=mt.KeyConstraint(
            name="pk_items", columns=["id"], enforcement="auto"
        ),
        unique_keys=[
            mt.KeyConstraint(name="uq_items_code", columns=["code"], enforcement="auto")
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_items_parent",
                columns=["parent_id"],
                ref_unique_id="entity.shop.items",
                referenced_columns=["id"],
                enforcement="auto",
            )
        ],
        checks=[
            mt.Check(name="ck_items_amount", expression="amount >= 0", enforcement="auto")
        ],
        original_file_path="models/items.yml",
    )


def test_ac_ora_001_all_auto_constraints_native_and_no_transactional_ddl():
    core = _dependency("dialect-core")
    mt = _dependency("manifest-types")

    d = dialect_oracle.dialect()
    caps = field(d, "capabilities")

    resolved = core.resolve_enforcement(_node(mt), caps)
    modes = field(resolved, "modes")
    kinds = field(resolved, "kinds")

    expected = {
        "pk_items": "primary_key",
        "uq_items_code": "unique",
        "fk_items_parent": "foreign_key",
        "ck_items_amount": "check",
    }
    for name, kind in expected.items():
        assert name in modes, (name, modes)
        assert modes[name] == "native", (name, modes[name])
        assert kinds[name] == kind, (name, kinds[name])

    assert field(caps, "transactional_ddl") is False