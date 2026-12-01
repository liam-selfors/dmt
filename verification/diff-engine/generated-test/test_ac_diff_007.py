# hotdocs-criterion: sha256:d503866f144f981fc4ea6a8aef3c627d99fd1f080138d1d007c2d8f6e2487d53
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_package(path, module_name):
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=[os.path.dirname(path)]
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    out = []
    for p in Path(diff_engine.__file__).resolve().parents:
        if p.name == "gen":
            out.append(p)
    for p in [Path.cwd()] + list(Path.cwd().resolve().parents):
        g = p / "gen"
        if g.is_dir() and g not in out:
            out.append(g)
    return out


def _dep(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            candidates.append((flat, False))
        elif pkg.is_file():
            candidates.append((pkg, True))
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f:
            real = os.path.realpath(f)
            for path, _ in candidates:
                if real == os.path.realpath(str(path)):
                    return existing
        if not candidates:
            return existing
    assert candidates, "dependency not found: " + slug
    path, is_pkg = candidates[0]
    if is_pkg:
        return _load_package(str(path), module_name)
    return load_module(str(path), module_name)


def _meta():
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.1.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "test",
    }


def _column(mt, meta=None):
    return mt.Column(
        name="amount",
        type="decimal(10,2)",
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta=dict(meta or {}),
        renamed_from=None,
    )


def _entity(mt, checks):
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[_column(mt)],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=checks,
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def _table(mt, checks):
    return mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[_column(mt, {"physical_type": "DECIMAL(10,2)"})],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=checks,
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )


def _manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=_meta(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(n, "unique_id"): n for n in nodes},
    )


def _check(mt, name, expr):
    return mt.Check(name=name, expression=expr, enforcement="auto")


def _dialect(dc, constraint_names):
    d = dc.BaseDialect()
    d.capabilities = dataclasses.replace(d.capabilities, constraint_names=constraint_names)
    return d


CHECK_NAMES = {"ck_t_1", "t_amount_check"}


def _detail_name(c):
    detail = field(c, "detail") or {}
    if isinstance(detail, dict):
        return detail.get("name")
    return getattr(detail, "name", None)


def _check_changes(cs):
    out = []
    for c in field(cs, "changes"):
        kind = field(c, "kind")
        if kind not in ("add_constraint", "drop_constraint"):
            continue
        ckind = field(c, "constraint_kind")
        cname = field(c, "constraint")
        if ckind == "check" or cname in CHECK_NAMES or _detail_name(c) in CHECK_NAMES:
            out.append(c)
    return out


def test_ac_diff_007_named_check_changed_vs_unnamed_equivalent():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    modes = {"entity.shop.t": {"ck_t_1": "native"}}

    # First: constraint_names true; previous holds a non-equivalent expression.
    desired = _manifest(mt, [_entity(mt, [_check(mt, "ck_t_1", "amount >= 0")])])
    previous = _manifest(mt, [_entity(mt, [_check(mt, "ck_t_1", "amount > 0")])])
    catalog = _manifest(
        mt, [_table(mt, [_check(mt, "ck_t_1", "(amount > 0)")])], project_name=None
    )
    cs1 = diff_engine.diff(desired, catalog, _dialect(dc, True), modes, previous=previous)
    changes1 = _check_changes(cs1)
    assert [field(c, "kind") for c in changes1] == ["drop_constraint", "add_constraint"], changes1
    drop, add = changes1
    assert field(drop, "constraint") == "ck_t_1" or _detail_name(drop) == "ck_t_1"
    assert field(add, "constraint") == "ck_t_1"

    # Second: constraint_names false; catalog has an equivalent check under a platform name.
    desired2 = _manifest(mt, [_entity(mt, [_check(mt, "ck_t_1", "amount >= 0")])])
    catalog2 = _manifest(
        mt, [_table(mt, [_check(mt, "t_amount_check", "(amount >= 0)")])], project_name=None
    )
    cs2 = diff_engine.diff(desired2, catalog2, _dialect(dc, False), modes)
    assert _check_changes(cs2) == []