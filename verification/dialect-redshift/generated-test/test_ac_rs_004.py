# hotdocs-criterion: sha256:b305f5e0500315ba294c427541d2b37172bbe710054629f057724ca9e883b9a9
import importlib.util
import os
import sys
from pathlib import Path

import dialect_redshift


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
        p for p in Path(dialect_redshift.__file__).resolve().parents if p.name == "gen"
    )


def _manifest_types():
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node(physical):
    mt = _manifest_types()
    columns = [
        mt.Column(
            name="id", type="bigint", nullable=True, default=None, identity=False,
            description="", classification=None, tags=[], accepted_values=None,
            meta={}, renamed_from=None,
        ),
        mt.Column(
            name="d", type="date", nullable=True, default=None, identity=False,
            description="", classification=None, tags=[], accepted_values=None,
            meta={}, renamed_from=None,
        ),
    ]
    return mt.Node(
        unique_id="entity.shop.t", resource_type="entity", package="shop",
        name="t", database=None, schema="core", source_name=None,
        description="", subject_area=None, tags=[], owner=None, meta={},
        columns=columns, primary_key=None, unique_keys=[], foreign_keys=[],
        checks=[], indexes=[], physical=physical, grants=[], renamed_from=None,
        original_file_path="models/t.yml",
    )


def test_ac_rs_004_create_table_renders_options_in_order():
    d = dialect_redshift.dialect()
    node = _node(
        {
            "redshift": {
                "diststyle": "key",
                "distkey": "id",
                "sortkey": ["d", "id"],
                "backup": False,
            }
        }
    )
    statements = d.create_table(node, {})
    creates = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(creates) == 1, statements
    stmt = creates[0]
    assert stmt.endswith(
        ") DISTSTYLE KEY DISTKEY (id) COMPOUND SORTKEY (d, id) BACKUP NO"
    ), stmt


def test_ac_rs_004_distkey_with_other_diststyle():
    d = dialect_redshift.dialect()
    messages = d.validate_physical({"diststyle": "even", "distkey": "id"})
    assert list(messages) == ["distkey requires diststyle key"], messages


def test_ac_rs_004_bad_sortkey_style():
    d = dialect_redshift.dialect()
    messages = list(d.validate_physical({"sortkey_style": "zigzag"}))
    assert len(messages) == 1, messages
    assert messages[0].startswith("sortkey_style must be "), messages


def test_ac_rs_004_unknown_option():
    d = dialect_redshift.dialect()
    messages = list(d.validate_physical({"colour": 1}))
    assert messages == ["unknown physical option colour"], messages