# hotdocs-criterion: sha256:1e3331c0bbfba4036280619b587e5b005237e17b08f7adcd8872eceeece3592b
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


def _candidate_gen_dirs():
    dirs = []
    try:
        for p in Path(diff_engine.__file__).resolve().parents:
            if p.name == "gen":
                dirs.append(p)
    except Exception:
        pass
    for p in [Path(__file__).resolve()] + list(Path(__file__).resolve().parents):
        g = p / "gen"
        if g.is_dir():
            dirs.append(g)
    g = Path(os.getcwd()) / "gen"
    if g.is_dir():
        dirs.append(g)
    return dirs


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
    raise RuntimeError("cannot locate dependency " + slug)


_CACHE = {}


def _dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    module = None
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            module = existing
    if module is None:
        module = load_module(str(path), module_name)
    _CACHE[slug] = module
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_dialect(comments):
    dialect_core = _dep("dialect-core")
    Base = dialect_core.BaseDialect
    shared = getattr(Base, "capabilities", None)
    if shared is None or not dataclasses.is_dataclass(shared):
        shared = Base().capabilities
    caps = dataclasses.replace(shared, dialect="duckdb", comments=comments)

    class FakeDialect(Base):
        name = "duckdb"
        variant = None

        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.name = "duckdb"
            self.variant = None
            self.capabilities = caps

    FakeDialect.capabilities = caps
    return FakeDialect()


def _manifests():
    mt = _dep("manifest-types")
    entity = mt.Node(
        unique_id="entity.shop.a",
        resource_type="entity",
        package="shop",
        name="a",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer"),
            mt.Column(name="note", type="integer", nullable=True, description="A note"),
            mt.Column(name="plain", type="integer", nullable=True),
        ],
        original_file_path="models/a.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.a": entity},
    )
    table = mt.Node(
        unique_id="table.core.a",
        resource_type="table",
        name="a",
        schema="core",
        columns=[mt.Column(name="id", type="integer")],
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.a": table},
    )
    return manifest, catalog


def _summary(cs):
    return [
        (
            field(c, "kind"),
            field(c, "column"),
            field(c, "classification"),
            field(c, "relation_key"),
            field(c, "unique_id"),
        )
        for c in field(cs, "changes")
    ]


def test_ac_diff_027_comments_true():
    manifest, catalog = _manifests()
    cs = diff_engine.diff(manifest, catalog, _make_dialect(True), {"entity.shop.a": {}})
    changes = list(field(cs, "changes"))
    assert _summary(cs) == [
        ("add_column", "note", "additive", "core.a", "entity.shop.a"),
        ("add_column", "plain", "additive", "core.a", "entity.shop.a"),
        ("alter_column_comment", "note", "safe", "core.a", "entity.shop.a"),
    ]
    assert dict(field(changes[0], "detail")) == {"requires_empty_table": False}
    assert dict(field(changes[1], "detail")) == {"requires_empty_table": False}
    assert dict(field(changes[2], "detail")) == {"from": "", "to": "A note"}


def test_ac_diff_027_comments_false():
    manifest, catalog = _manifests()
    cs = diff_engine.diff(manifest, catalog, _make_dialect(False), {"entity.shop.a": {}})
    assert _summary(cs) == [
        ("add_column", "note", "additive", "core.a", "entity.shop.a"),
        ("add_column", "plain", "additive", "core.a", "entity.shop.a"),
    ]