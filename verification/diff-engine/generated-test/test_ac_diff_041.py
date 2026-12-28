# hotdocs-criterion: sha256:6f531d68a5453df34458245e280a9b6c3bb7c54efa7ea602853741a9eb007b60
"""AC-DIFF-041: an entity whose relation key exists in the catalog is matched
by that key even when it has renamed_from; the renamed_from table is not
renamed and, with previous None, is listed as unmanaged."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    dirs = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen" and p.is_dir() and p not in dirs:
            dirs.append(p)
        candidate = p / "gen"
        if candidate.is_dir() and candidate not in dirs:
            dirs.append(candidate)
    return dirs


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = _dependency_path(slug)
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


def _column(mt):
    return mt.Column(name="id", type="integer", nullable=True, default=None,
                     identity=False, description="")


def _entity(mt, name, renamed_from=None):
    return mt.Node(
        unique_id="entity.shop." + name,
        resource_type="entity",
        package="shop",
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[_column(mt)],
        renamed_from=renamed_from,
        original_file_path="models/" + name + ".yml",
    )


def _table(mt, name):
    return mt.Node(
        unique_id="table.core." + name,
        resource_type="table",
        package=None,
        name=name,
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[_column(mt)],
        renamed_from=None,
        original_file_path=None,
    )


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def test_ac_diff_041_existing_relation_key_wins_over_renamed_from():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    manifest = _manifest(mt, [_entity(mt, "b", renamed_from="a")], "shop")
    catalog = _manifest(mt, [_table(mt, "a"), _table(mt, "b")], None)
    modes = {"entity.shop.b": {}}

    result = diff_engine.diff(manifest, catalog, dc.BaseDialect(), modes, previous=None)

    changes = list(field(result, "changes"))
    kinds = [field(c, "kind") for c in changes]
    assert "rename_table" not in kinds, changes
    assert [c for c in changes if field(c, "relation_key") == "core.b"] == [], changes
    assert list(field(result, "unmanaged")) == ["core.a"]