# hotdocs-criterion: sha256:114334abcdd1401b69358991eed8ed458f7bd86b80ea786e2f82305a4e27cd07
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node(mt, unique_id, schema, name):
    return mt.Node(
        unique_id=unique_id,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema=schema,
        source_name=None,
        description="",
        original_file_path="models/" + name + ".yml",
    )


def _manifest(mt, nodes):
    return mt.Manifest(
        metadata={
            "dmt_schema_version": 1,
            "dmt_version": "0.0.0",
            "generated_at": "2026-11-16T10:00:00Z",
            "invocation_id": "x",
        },
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def test_ac_dcore_023_with_stored_names_quotes_stored_names():
    mt = _manifest_types()
    target = _node(mt, "entity.shop.zz_target", "shop", "zz_target")
    cust = _node(mt, "entity.shop.Customer", "shop", "Customer")
    m = _manifest(mt, [target, cust])

    d = dialect_core.BaseDialect()
    bound = d.bind(m)
    assert bound is d

    q = d.with_stored_names({"Customer", "Email"})

    # base fold is identity
    assert d.fold_identifier("Customer") == "Customer"

    # same class
    assert type(q) is dialect_core.BaseDialect

    # stored names quoted, others render as the original does
    assert q.quote_identifier("Customer") == '"Customer"'
    assert q.quote_identifier("customer") == "customer"
    assert q.quote_identifier("select") == '"select"'

    # original unchanged
    assert d.quote_identifier("Customer") == "Customer"

    # relation through the copy
    assert q.relation(cust) == 'shop."Customer"'

    # q's bound manifest is m: a foreign key resolves its target through it
    fk = mt.ForeignKey(
        name="fk_x",
        columns=["target_id"],
        ref_unique_id="entity.shop.zz_target",
        referenced_columns=["target_id"],
    )
    q_body = q.constraint_body("foreign_key", fk)
    d_body = d.constraint_body("foreign_key", fk)
    assert "REFERENCES shop.zz_target (target_id)" in q_body
    assert q_body == d_body