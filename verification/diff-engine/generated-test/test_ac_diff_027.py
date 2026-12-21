# hotdocs-criterion: sha256:bf391647a591152eb97f06fb8eb8592a537602866b69a8c5185c4f74b97f206f
import dataclasses
import importlib.util
import sys
from pathlib import Path

import diff_engine


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    seen = []
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path.cwd().resolve())
    starts.append(Path(__file__).resolve())
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in seen:
                seen.append(p)
            g = p / "gen"
            if g.is_dir() and g not in seen:
                seen.append(g)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("cannot locate dependency " + repr(slug))


_CACHE = {}


def _load_dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        _CACHE[slug] = existing
        return existing
    path = _dep_path(slug)
    mod = load_module(path, module_name)
    _CACHE[slug] = mod
    return mod


def _manifest():
    mt = _load_dep("manifest-types")
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "entity.shop.a": mt.Node(
                unique_id="entity.shop.a",
                resource_type="entity",
                package="shop",
                name="a",
                schema="core",
                columns=[
                    mt.Column(name="id", type="bigint", nullable=False),
                    mt.Column(name="note", type="string", nullable=True,
                              description="A note"),
                    mt.Column(name="plain", type="string", nullable=True),
                ],
                original_file_path="models/a.yml",
            )
        },
    )


def _catalog():
    mt = _load_dep("manifest-types")
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={
            "table.core.a": mt.Node(
                unique_id="table.core.a",
                resource_type="table",
                package=None,
                name="a",
                schema="core",
                columns=[
                    mt.Column(name="id", type="bigint", nullable=False,
                              meta={"physical_type": "BIGINT"}),
                ],
                original_file_path=None,
            )
        },
    )


def _dialect(comments):
    dc = _load_dep("dialect-core")
    d = dc.BaseDialect()
    caps = d.capabilities
    if dataclasses.is_dataclass(caps):
        new_caps = dataclasses.replace(caps, comments=comments)
    else:
        new_caps = dict(caps)
        new_caps["comments"] = comments
    d.capabilities = new_caps
    return d


def _run(comments):
    manifest = _manifest()
    catalog = _catalog()
    dialect = _dialect(comments)
    result = diff_engine.diff(manifest, catalog, dialect, {"entity.shop.a": {}})
    return list(field(result, "changes"))


def test_ac_diff_027_comments_true_adds_comment_change_for_described_column():
    changes = _run(True)
    kinds = sorted(field(c, "kind") for c in changes)
    assert kinds == ["add_column", "add_column", "alter_column_comment"], kinds

    added = sorted(field(c, "column") for c in changes if field(c, "kind") == "add_column")
    assert added == ["note", "plain"]

    comments = [c for c in changes if field(c, "kind") == "alter_column_comment"]
    assert len(comments) == 1
    comment = comments[0]
    assert field(comment, "column") == "note"
    assert field(comment, "classification") == "safe"
    assert dict(field(comment, "detail")) == {"from": "", "to": "A note"}


def test_ac_diff_027_comments_false_only_add_columns():
    changes = _run(False)
    kinds = sorted(field(c, "kind") for c in changes)
    assert kinds == ["add_column", "add_column"], kinds
    added = sorted(field(c, "column") for c in changes)
    assert added == ["note", "plain"]