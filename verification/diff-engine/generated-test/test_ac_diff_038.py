# hotdocs-criterion: sha256:53d943ab49231e205da1f99f87b4d17fbc536e8f90176fdbcf3ef54c78f3d6ca
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dirs():
    dirs = []
    starts = []
    f = getattr(diff_engine, "__file__", None)
    if f:
        starts.append(Path(f).resolve())
    starts.append(Path(os.getcwd()).resolve() / "x")
    starts.append(Path(__file__).resolve())
    for s in starts:
        for p in s.parents:
            if p.name == "gen" and p not in dirs:
                dirs.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    return dirs


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for g in _gen_dirs():
        base = g / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), module_name)
        if pkg.is_file():
            return load_module(str(pkg), module_name)
    raise RuntimeError("cannot locate dependency " + slug)


_CACHE = {}


def _deps():
    if not _CACHE:
        _CACHE["mt"] = _load_dep("manifest-types")
        _CACHE["dc"] = _load_dep("dialect-core")
    return _CACHE["mt"], _CACHE["dc"]


def _dialect():
    mt, dc = _deps()
    base_caps = dc.BaseDialect.capabilities
    caps = dataclasses.replace(base_caps, dialect="duckdb", comments=True)

    class Cm(dc.BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = caps

    d = Cm()
    if d.capabilities is not caps:
        d.capabilities = caps
    return d


def _manifest(nodes, project_name):
    mt, _ = _deps()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _catalog():
    mt, _ = _deps()
    node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="a", type="integer", nullable=True, default=None,
                      identity=False, description=None),
            mt.Column(name="b", type="integer", nullable=True, default=None,
                      identity=False, description="old"),
        ],
        original_file_path=None,
    )
    return _manifest({"table.core.t": node}, None)


def _desired(table_desc, a_desc, b_desc):
    mt, _ = _deps()
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description=table_desc,
        columns=[
            mt.Column(name="a", type="integer", nullable=True, default=None,
                      identity=False, description=a_desc),
            mt.Column(name="b", type="integer", nullable=True, default=None,
                      identity=False, description=b_desc),
        ],
        original_file_path="models/t.yml",
    )
    return _manifest({"entity.shop.t": node}, "shop")


MODES = {"entity.shop.t": {}}


def test_ac_diff_038_comment_changes():
    cs = diff_engine.diff(_desired("T", "A", ""), _catalog(), _dialect(), MODES, previous=None)
    changes = list(field(cs, "changes"))
    got = [
        (field(c, "kind"), field(c, "column"), dict(field(c, "detail")))
        for c in changes
    ]
    assert got == [
        ("alter_table_comment", None, {"from": "", "to": "T"}),
        ("alter_column_comment", "a", {"from": "", "to": "A"}),
        ("alter_column_comment", "b", {"from": "old", "to": ""}),
    ]
    for c in changes:
        assert field(c, "unique_id") == "entity.shop.t"
        assert field(c, "relation_key") == "core.t"
        assert field(c, "classification") == "safe"


def test_ac_diff_038_no_changes_when_equal():
    cs = diff_engine.diff(_desired("", "", "old"), _catalog(), _dialect(), MODES, previous=None)
    assert list(field(cs, "changes")) == []