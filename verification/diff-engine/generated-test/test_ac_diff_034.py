# hotdocs-criterion: sha256:0eccd63d63439ba0751ffcce122158b8ffbccfe6387078ab6117adda57365167
"""AC-DIFF-034 (R-DIFF-021): generated columns and serial columns in diff."""

import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


_CACHE = {}


def _candidate_gen_dirs():
    dirs = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    try:
        starts.append(Path.cwd().resolve() / "x")
    except Exception:
        pass
    for start in starts:
        for p in start.parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def _dependency(slug):
    module_name = slug.replace("-", "_")
    if module_name in _CACHE:
        return _CACHE[module_name]
    module = sys.modules.get(module_name)
    if module is None:
        for value in vars(diff_engine).values():
            if isinstance(value, types.ModuleType) and getattr(value, "__name__", None) == module_name:
                module = value
                break
    if module is None:
        for gen in _candidate_gen_dirs():
            base = gen / slug
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            path = flat if flat.is_file() else pkg
            if path.is_file():
                module = load_module(str(path), module_name)
                break
    if module is None:
        pytest.fail("cannot locate dependency " + slug)
    _CACHE[module_name] = module
    return module


def mt():
    return _dependency("manifest-types")


def dc():
    return _dependency("dialect-core")


SERIAL = "nextval('core.t_id_seq'::regclass)"
OTHER = "nextval('core.other'::regclass)"
WARNING = "core.t.total is a generated column in the database ((id * 2)); the plan doesn't change it"


def _catalog():
    m = mt()
    cols = [
        m.Column(name="id", type="integer", nullable=False, default=None,
                 identity=True, default_printed=SERIAL),
        m.Column(name="n", type="integer", nullable=True, default=None,
                 identity=True, default_printed=None),
        m.Column(name="total", type="decimal(10,2)", nullable=True, default=None,
                 identity=False, description="",
                 meta={"physical_type": "DECIMAL(10,2)", "generated": "(id * 2)"}),
    ]
    node = m.Node(unique_id="table.core.t", resource_type="table", package=None,
                  name="t", database=None, schema="core", columns=cols,
                  original_file_path=None)
    return m.Manifest(metadata=m.new_metadata(), project_name=None,
                      target_name="dev", adapter_type="duckdb",
                      defaults={"enforcement": "auto", "strict_constraints": False},
                      nodes={"table.core.t": node})


def _manifest(id_column):
    m = mt()
    cols = [
        id_column,
        m.Column(name="n", type="integer", nullable=True, default=None, identity=True),
        m.Column(name="total", type="integer", nullable=False, default="0",
                 identity=False, description="Total"),
    ]
    node = m.Node(unique_id="entity.shop.t", resource_type="entity", package="shop",
                  name="t", database=None, schema="core", columns=cols,
                  original_file_path="models/t.yml")
    return m.Manifest(metadata=m.new_metadata(), project_name="shop",
                      target_name="dev", adapter_type="duckdb",
                      defaults={"enforcement": "auto", "strict_constraints": False},
                      nodes={"entity.shop.t": node})


def _run(id_column):
    result = diff_engine.diff(_manifest(id_column), _catalog(), dc().BaseDialect(),
                              {"entity.shop.t": {}})
    return list(field(result, "changes")), list(field(result, "warnings"))


def test_generated_column_and_serial_with_raw_default():
    changes, warnings = _run(
        mt().Column(name="id", type="integer", nullable=False, default=SERIAL,
                    default_sql=True, identity=False))
    assert len(changes) == 1, changes
    ch = changes[0]
    assert field(ch, "kind") == "alter_column_comment"
    assert field(ch, "column") == "total"
    assert field(ch, "relation_key") == "core.t"
    assert field(ch, "detail") == {"from": "", "to": "Total"}
    assert warnings == [WARNING]


def test_serial_with_different_raw_default():
    changes, warnings = _run(
        mt().Column(name="id", type="integer", nullable=False, default=OTHER,
                    default_sql=True, identity=False))
    defaults = [c for c in changes if field(c, "kind") == "alter_column_default"
                and field(c, "column") == "id"]
    assert len(defaults) == 1, changes
    assert field(defaults[0], "detail") == {"from": SERIAL, "to": OTHER, "sql": True}
    pairs = sorted((field(c, "kind"), field(c, "column")) for c in changes)
    assert pairs == sorted([("alter_column_default", "id"),
                            ("alter_column_comment", "total")])
    assert not any("identity" in w for w in warnings), warnings
    assert WARNING in warnings


def test_serial_with_identity_and_no_default():
    changes, warnings = _run(
        mt().Column(name="id", type="integer", nullable=False, default=None,
                    identity=True))
    assert [c for c in changes if field(c, "column") == "id"] == []
    assert not any("core.t.id" in w for w in warnings), warnings
    assert not any("identity" in w for w in warnings), warnings


def test_serial_with_neither_identity_nor_default():
    changes, warnings = _run(
        mt().Column(name="id", type="integer", nullable=False, default=None,
                    identity=False))
    assert any("cannot change identity of core.t.id" in w for w in warnings), warnings