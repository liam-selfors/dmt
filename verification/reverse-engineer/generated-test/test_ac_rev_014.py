# hotdocs-criterion: sha256:7f5dc596ee62c3bb548ac9e0b5d47c97b711becc58ab1f491bdbc9e0f5f028d6
"""AC-REV-014: column defaults are written from default / default_printed (R-REV-012)."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import reverse_engineer

yaml = pytest.importorskip("yaml")


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _catalog(columns):
    mt = _manifest_types()
    node = mt.Node(
        unique_id="table.shop.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="shop",
        columns=columns,
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.shop.t": node},
    )


def _col(name, type_, default, printed, identity=False):
    mt = _manifest_types()
    return mt.Column(
        name=name,
        type=type_,
        default=default,
        identity=identity,
        default_printed=printed,
    )


def _columns_by_name(files):
    assert "shop/t.yml" in files, sorted(files)
    data = yaml.safe_load(files["shop/t.yml"])
    entities = data["entities"]
    assert len(entities) == 1
    return {c["name"]: c for c in entities[0]["columns"]}


J_DEFAULT = "\nCASE\n    WHEN (now() > 'x  y'::text) THEN 1\n    ELSE 2\nEND"


def test_defaults_from_default_and_default_printed():
    columns = [
        _col("a", "string", "'new'", "'new'::shop.order_status"),
        _col("b", "timestamp", "current_timestamp", "now()"),
        _col("c", "date", "current_timestamp", "(now())::date"),
        _col("d", "date", "'now'", "('now'::text)::date"),
        _col("e", "string", "gen_random_uuid()", "gen_random_uuid()"),
        _col("f", "string", "'abc'", "'abc'::character varying(2)"),
        _col("g", "bigint", "nextval('shop.shared'::regclass)", "nextval('shop.shared'::regclass)"),
        _col("h", "decimal(10,2)", "-1.5", "'-1.5'::numeric"),
        _col("i", "string", "ARRAY['a'::text, 'b'::text]", "ARRAY['a'::text, 'b'::text]"),
        _col("j", "integer", J_DEFAULT, J_DEFAULT),
        _col("k", "string", "'a::b'", "'a::b'::text"),
        _col("l", "string", "'x'", None),
        _col("m", "string", "upper('x')", None),
        _col("n", "string", None, None),
    ]
    files = reverse_engineer.to_model_files(_catalog(columns))
    cols = _columns_by_name(files)

    expected = {
        "a": "'new'",
        "b": "current_timestamp",
        "c": {"sql": "(now())::date"},
        "d": {"sql": "('now'::text)::date"},
        "e": {"sql": "gen_random_uuid()"},
        "f": {"sql": "'abc'::character varying(2)"},
        "g": {"sql": "nextval('shop.shared'::regclass)"},
        "h": "-1.5",
        "i": {"sql": "ARRAY['a'::text, 'b'::text]"},
        "j": {"sql": "CASE WHEN (now() > 'x  y'::text) THEN 1 ELSE 2 END"},
        "k": "'a::b'",
        "l": "'x'",
        "m": {"sql": "upper('x')"},
    }
    for name, want in expected.items():
        assert name in cols, name
        assert "default" in cols[name], name
        assert cols[name]["default"] == want, (name, cols[name]["default"])
    assert "n" in cols
    assert "default" not in cols["n"]


def test_identity_columns_have_no_default():
    columns = [
        _col("id", "integer", None, "nextval('shop.t_id_seq'::regclass)", identity=True),
        _col("code", "string", None, None, identity=True),
    ]
    files = reverse_engineer.to_model_files(_catalog(columns))
    cols = _columns_by_name(files)

    assert cols["id"].get("identity") is True
    assert "default" not in cols["id"]
    assert "identity" not in cols["code"]
    assert "default" not in cols["code"]