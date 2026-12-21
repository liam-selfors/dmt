# hotdocs-criterion: sha256:e51fa13c074becddea77f12c4c33413af98f0466ea37e2f8eaa18d5b6ce07bd6
"""AC-DIFF-013: checks are matched by name (constraint_names true) or by
equivalent expression (constraint_names false); a same-named check whose
expression is not equivalent is dropped then re-added; a missing check is
added exactly once."""

import copy
import dataclasses
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import diff_engine


CK = "ck_t_status_values"
UID = "entity.shop.t"
CONSTRAINT_KINDS = {"add_constraint", "drop_constraint", "validate_constraint"}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _candidate_roots():
    roots = []
    seen = set()

    def add(p):
        try:
            p = Path(p).resolve()
        except Exception:
            return
        key = str(p)
        if key not in seen:
            seen.add(key)
            roots.append(p)

    starts = []
    for s in (getattr(diff_engine, "__file__", None), os.getcwd(), __file__):
        if s:
            starts.append(Path(s))
    for entry in sys.path:
        if entry:
            starts.append(Path(entry))
    for start in starts:
        add(start)
        try:
            for parent in Path(start).resolve().parents:
                add(parent)
        except Exception:
            pass
    return roots


def _module_path(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _find_dep(slug):
    module_name = slug.replace("-", "_")
    roots = _candidate_roots()
    for root in roots:
        try:
            if root.name == "gen":
                path = _module_path(root / slug, module_name)
                if path is not None:
                    return root.parent, path
            path = _module_path(root / "gen" / slug, module_name)
            if path is not None:
                return root, path
            path = _module_path(root / slug, module_name)
            if path is not None:
                return None, path
        except Exception:
            continue
    # Limited downward search from cwd and diff_engine's directory.
    starts = [Path(os.getcwd())]
    if getattr(diff_engine, "__file__", None):
        starts.append(Path(diff_engine.__file__).resolve().parent)
        starts.extend(list(Path(diff_engine.__file__).resolve().parents)[:3])
    for start in starts:
        base_depth = len(Path(start).parts)
        try:
            for dirpath, dirnames, _files in os.walk(str(start)):
                depth = len(Path(dirpath).parts) - base_depth
                dirnames[:] = [
                    d for d in dirnames
                    if not d.startswith(".") and d not in ("node_modules", "__pycache__")
                ]
                if depth >= 4:
                    dirnames[:] = []
                if Path(dirpath).name == slug:
                    path = _module_path(Path(dirpath), module_name)
                    if path is not None:
                        parent = Path(dirpath).parent
                        root = parent.parent if parent.name == "gen" else None
                        return root, path
        except Exception:
            continue
    return None, None


def _module_from_engine(module_name):
    mod = sys.modules.get(module_name)
    if isinstance(mod, types.ModuleType):
        return mod
    for value in list(vars(diff_engine).values()):
        if isinstance(value, types.ModuleType):
            name = getattr(value, "__name__", "") or ""
            if name == module_name or name.endswith("." + module_name) or name.endswith(module_name):
                return value
    return None


def _trigger_engine_loading():
    empty = types.SimpleNamespace(
        metadata={}, project_name=None, target_name="dev", adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False}, nodes={},
    )
    try:
        diff_engine.diff(empty, empty, None, {})
    except Exception:
        pass


_FOUND_ROOT = []


def _dep(slug):
    module_name = slug.replace("-", "_")
    mod = _module_from_engine(module_name)
    if mod is not None:
        return mod
    root, path = _find_dep(slug)
    if path is not None:
        if root is not None:
            _FOUND_ROOT.append(root)
        existing = sys.modules.get(module_name)
        if existing is not None:
            existing_file = getattr(existing, "__file__", None)
            if existing_file and os.path.realpath(existing_file) == os.path.realpath(
                str(path)
            ):
                return existing
        return load_module(str(path), module_name)
    _trigger_engine_loading()
    mod = _module_from_engine(module_name)
    if mod is not None:
        return mod
    pytest.fail("cannot locate dependency " + slug)


@pytest.fixture(scope="module")
def mt():
    return _dep("manifest-types")


@pytest.fixture(scope="module")
def dc(mt):
    return _dep("dialect-core")


@pytest.fixture(scope="module")
def repo_root(mt, dc):
    for root in _FOUND_ROOT:
        if (Path(root) / "gen" / "dialect-core").is_dir() and (
            Path(root) / "gen" / "manifest-types"
        ).is_dir():
            return str(root)
    return None


MODES = {UID: {CK: "native"}}


def run_diff(manifest, catalog, dialect, repo_root, previous=None):
    kwargs = {"previous": previous}
    if repo_root is not None:
        kwargs["repo_root"] = repo_root
    return diff_engine.diff(manifest, catalog, dialect, MODES, **kwargs)


def make_dialect(dc, constraint_names):
    base_caps = dc.BaseDialect().capabilities
    caps = dataclasses.replace(base_caps, constraint_names=constraint_names)

    d = dc.BaseDialect()
    try:
        d.capabilities = caps
        if d.capabilities.constraint_names is constraint_names:
            return d
    except Exception:
        pass

    class TestDialect(dc.BaseDialect):
        @property
        def capabilities(self):
            own = self.__dict__.get("_ac_caps")
            if own is not None:
                return own
            return self.__dict__.get("_ac_base_caps", base_caps)

        @capabilities.setter
        def capabilities(self, value):
            self.__dict__["_ac_base_caps"] = value

    d = TestDialect()
    d.__dict__["_ac_caps"] = caps
    assert d.capabilities.constraint_names is constraint_names
    return d


def make_entity(mt, accepted):
    return mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[
            mt.Column(name="status", type="string", accepted_values=list(accepted))
        ],
        checks=[],
        original_file_path="models/t.yml",
    )


def make_manifest(mt, accepted):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={UID: make_entity(mt, accepted)},
    )


def make_catalog(mt, checks):
    table = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[
            mt.Column(
                name="status",
                type="string",
                meta={"physical_type": "VARCHAR"},
            )
        ],
        checks=[mt.Check(name=n, expression=e) for n, e in checks],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": table},
    )


def check_changes(change_set):
    out = []
    for ch in field(change_set, "changes"):
        if field(ch, "kind") in CONSTRAINT_KINDS:
            out.append(ch)
    return out


def summary(changes):
    return [(field(c, "kind"), field(c, "constraint")) for c in changes]


def test_accepted_value_check_rendering(mt, dc):
    checks = dc.accepted_value_checks(make_entity(mt, ["a", "b"]))
    assert len(checks) == 1
    assert field(checks[0], "name") == CK
    assert field(checks[0], "expression") == "status IN ('a', 'b')"


def test_named_equal_check_gives_no_change(mt, dc, repo_root):
    manifest = make_manifest(mt, ["a", "b"])
    previous = copy.deepcopy(manifest)
    catalog = make_catalog(mt, [(CK, "(status IN ('a', 'b'))")])
    result = run_diff(
        manifest, catalog, make_dialect(dc, True), repo_root, previous=previous
    )
    assert summary(check_changes(result)) == []


def test_unnamed_equivalent_check_gives_no_change(mt, dc, repo_root):
    manifest = make_manifest(mt, ["a", "b"])
    catalog = make_catalog(mt, [("t_status_check", "(status IN ('a', 'b'))")])
    result = run_diff(manifest, catalog, make_dialect(dc, False), repo_root)
    assert summary(check_changes(result)) == []


def test_named_changed_check_drops_then_adds(mt, dc, repo_root):
    manifest = make_manifest(mt, ["a", "b"])
    previous = make_manifest(mt, ["a"])
    catalog = make_catalog(mt, [(CK, "(status IN ('a'))")])
    result = run_diff(
        manifest, catalog, make_dialect(dc, True), repo_root, previous=previous
    )
    assert summary(check_changes(result)) == [
        ("drop_constraint", CK),
        ("add_constraint", CK),
    ]


def test_missing_check_added_exactly_once(mt, dc, repo_root):
    manifest = make_manifest(mt, ["a", "b"])
    previous = copy.deepcopy(manifest)
    catalog = make_catalog(mt, [])
    result = run_diff(
        manifest, catalog, make_dialect(dc, True), repo_root, previous=previous
    )
    adds = [
        c for c in field(result, "changes") if field(c, "kind") == "add_constraint"
    ]
    assert len(adds) == 1
    assert field(adds[0], "constraint") == CK