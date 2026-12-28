# hotdocs-criterion: sha256:475257dcf348f19be14e96fdcdcf46470095e0304d7dc1ceb2b5dfb07ee34bfb
"""AC-DIFF-009: indexes are matched by name case-insensitively and compared
only when capabilities.indexes is true (R-DIFF-009)."""

import dataclasses
import importlib.util
import os
import sys
import types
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


def _candidate_files(slug):
    module_name = slug.replace("-", "_")
    gens = [p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen"]
    out = []
    for gen in gens:
        for d in (slug, "comp-" + slug):
            base = gen / d
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            if flat.is_file():
                out.append(flat)
            elif pkg.is_file():
                out.append(pkg)
    return out


def _already_loaded(module_name, required):
    # Prefer the copy diff_engine itself uses, so classes are shared.
    seen = []
    for v in list(vars(diff_engine).values()):
        if isinstance(v, types.ModuleType):
            seen.append(v)
    seen.extend(list(sys.modules.values()))
    for m in seen:
        if not isinstance(m, types.ModuleType):
            continue
        name = getattr(m, "__name__", "") or ""
        f = getattr(m, "__file__", None) or ""
        if (
            name == module_name
            or name.endswith("." + module_name)
            or os.path.basename(f) == module_name + ".py"
            or os.path.basename(os.path.dirname(f)) == module_name
        ):
            if all(hasattr(m, r) for r in required):
                return m
    return None


_CACHE = {}


def _dependency(slug, required):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    mod = _already_loaded(module_name, required)
    if mod is None:
        files = _candidate_files(slug)
        assert files, "cannot locate dependency " + slug
        path = files[0]
        existing = sys.modules.get(module_name)
        if existing is not None and os.path.realpath(
            getattr(existing, "__file__", "") or ""
        ) == os.path.realpath(str(path)):
            mod = existing
        else:
            mod = load_module(str(path), module_name)
    _CACHE[slug] = mod
    return mod


def _mt():
    return _dependency("manifest-types", ("Manifest", "Node", "Column", "Index"))


def _dcore():
    return _dependency("dialect-core", ("BaseDialect", "Capabilities"))


def _make_dialect(indexes):
    dcore = _dcore()
    caps = dataclasses.replace(
        dcore.BaseDialect.capabilities, dialect="duckdb", indexes=indexes
    )

    class FakeDialect(dcore.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.capabilities = caps

    return FakeDialect()


def _columns():
    mt = _mt()
    return [mt.Column(name=n, type="integer") for n in ("a", "b", "c", "z")]


def _metadata():
    mt = _mt()
    return mt.new_metadata()


def _manifest():
    mt = _mt()
    node = mt.Node(
        unique_id="entity.shop.orders",
        resource_type="entity",
        package="shop",
        name="orders",
        schema="core",
        columns=_columns(),
        indexes=[
            mt.Index(name="ix_a", columns=["a"]),
            mt.Index(name="ix_b", columns=["b"]),
        ],
        original_file_path="models/orders.yml",
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.orders": node},
    )


def _catalog():
    mt = _mt()
    node = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        schema="core",
        columns=_columns(),
        indexes=[
            mt.Index(name="IX_A", columns=["a"]),
            mt.Index(name="ix_b", columns=["c"]),
            mt.Index(name="ix_z", columns=["z"]),
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.orders": node},
    )


def _index_changes(change_set):
    out = []
    for c in field(change_set, "changes"):
        if field(c, "kind") in ("add_index", "drop_index") or field(
            c, "constraint_kind"
        ) == "index":
            out.append(c)
    return out


def test_indexes_matched_case_insensitively_when_supported():
    result = diff_engine.diff(
        _manifest(), _catalog(), _make_dialect(True), {"entity.shop.orders": {}}
    )
    changes = _index_changes(result)
    got = [(field(c, "kind"), field(c, "constraint")) for c in changes]
    assert got == [
        ("add_index", "ix_b"),
        ("drop_index", "ix_b"),
        ("drop_index", "ix_z"),
    ]
    for c in changes:
        assert field(c, "constraint_kind") == "index"
        assert field(c, "classification") == "safe"
        assert field(c, "relation_key") == "core.orders"
        assert field(c, "unique_id") == "entity.shop.orders"
    for c in field(result, "changes"):
        name = field(c, "constraint")
        assert name is None or name.lower() != "ix_a"


def test_no_index_changes_when_indexes_unsupported():
    result = diff_engine.diff(
        _manifest(), _catalog(), _make_dialect(False), {"entity.shop.orders": {}}
    )
    assert _index_changes(result) == []