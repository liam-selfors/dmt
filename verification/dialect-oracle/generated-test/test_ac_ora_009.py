# hotdocs-criterion: sha256:2202008de7bf47b1231465f4418194509265e94b2acd58a8f914497608779db9
import importlib.util
import sys
from pathlib import Path

import dialect_oracle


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


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _orders_node():
    mt = _manifest_types()
    return mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/orders.yml",
    )


def test_limit_query():
    d = dialect_oracle.dialect()
    assert (
        d.limit_query("SELECT 1", 5)
        == "SELECT * FROM (SELECT 1) dmt_s FETCH FIRST 5 ROWS ONLY"
    )


def test_render_default():
    d = dialect_oracle.dialect()
    assert d.render_default("true") == "1"
    assert d.render_default("false") == "0"
    assert d.render_default("CURRENT_DATE") == "CURRENT_DATE"


def test_grant_all():
    d = dialect_oracle.dialect()
    o = _orders_node()
    result = d.grant(o, {"privilege": "all", "to": ["analyst"]})
    assert list(result) == ["GRANT ALL PRIVILEGES ON core.orders TO analyst"]


def test_grant_select_multiple_roles():
    d = dialect_oracle.dialect()
    o = _orders_node()
    result = d.grant(o, {"privilege": "select", "to": ["analyst", "bi"]})
    assert list(result) == [
        "GRANT SELECT ON core.orders TO analyst",
        "GRANT SELECT ON core.orders TO bi",
    ]


def test_revoke_select():
    d = dialect_oracle.dialect()
    o = _orders_node()
    result = d.revoke(o, {"privilege": "select", "to": ["bi"]})
    assert list(result) == ["REVOKE SELECT ON core.orders FROM bi"]