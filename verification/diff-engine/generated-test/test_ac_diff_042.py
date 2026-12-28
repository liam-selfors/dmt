# hotdocs-criterion: sha256:9431d7c939006ba627b69ad2d853dbb927cdbb7d756b9b93f7989dc4fb2261f0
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


def _candidate_gen_dirs():
    dirs = []
    try:
        here = Path(diff_engine.__file__).resolve()
        for p in here.parents:
            if p.name == "gen" and p not in dirs:
                dirs.append(p)
            g = p / "gen"
            if g.is_dir() and g not in dirs:
                dirs.append(g)
    except Exception:
        pass
    for start in (Path.cwd().resolve(), Path(__file__).resolve()):
        for p in [start] + list(start.parents):
            g = p / "gen"
            if g.is_dir() and g not in dirs:
                dirs.append(g)
    return dirs


def _find_dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _candidate_gen_dirs():
        for s in (slug, "comp-" + slug):
            base = gen / s
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _load_dep(slug, required_attrs):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and all(hasattr(existing, a) for a in required_attrs):
        return existing
    path = _find_dep_path(slug)
    assert path is not None, "could not locate dependency " + slug
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _deps():
    mt = _load_dep("manifest-types", ("Manifest", "Node", "Column"))
    dc = _load_dep("dialect-core", ("BaseDialect",))
    return mt, dc


def _col(mt, name, renamed_from=None):
    return mt.Column(name=name, type="integer", renamed_from=renamed_from)


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def test_ac_diff_042_renamed_from_ignored_when_name_matches():
    mt, dc = _deps()
    desired_node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=[_col(mt, "id"), _col(mt, "b", renamed_from="a")],
        original_file_path="models/t.yml",
    )
    catalog_node = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=[_col(mt, "id"), _col(mt, "a"), _col(mt, "b")],
        original_file_path=None,
    )
    manifest = _manifest(mt, [desired_node], "shop")
    catalog = _manifest(mt, [catalog_node], None)
    dialect = dc.BaseDialect()
    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=None)

    changes = list(field(result, "changes"))
    kinds = [field(c, "kind") for c in changes]
    assert "rename_column" not in kinds, kinds
    assert len(changes) == 1, [(field(c, "kind"), field(c, "column")) for c in changes]
    only = changes[0]
    assert field(only, "kind") == "drop_column"
    assert field(only, "column") == "a"
    assert field(only, "relation_key") == "core.t"
    assert field(only, "classification") == "destructive"