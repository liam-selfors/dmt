# hotdocs-criterion: sha256:e2e4e21b249f5d957b55a69abe8ffb788d6bcea63f8d08feaf340e39e7acd12f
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


def _gen_candidates():
    seen = []
    try:
        for p in Path(diff_engine.__file__).resolve().parents:
            if p.name == "gen":
                seen.append(p)
            if (p / "gen").is_dir():
                seen.append(p / "gen")
    except Exception:
        pass
    for p in [Path(__file__).resolve()] + list(Path(__file__).resolve().parents):
        if (p / "gen").is_dir():
            seen.append(p / "gen")
    if (Path.cwd() / "gen").is_dir():
        seen.append(Path.cwd() / "gen")
    return seen


def _dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _gen_candidates():
        base = gen / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        for path in (flat, pkg):
            if path.is_file():
                existing = sys.modules.get(module_name)
                if existing is not None and getattr(existing, "__file__", None):
                    try:
                        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                            return existing
                    except Exception:
                        pass
                return load_module(str(path), module_name)
    raise AssertionError("cannot locate dependency " + slug)


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_diff_031_postgres_index_options_compared():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")

    dialect = dc.BaseDialect()
    assert dialect.capabilities.indexes is True

    def columns():
        return [
            mt.Column(name="id", type="integer"),
            mt.Column(name="label", type="integer"),
        ]

    catalog_indexes = [
        mt.Index(name="ix_a", columns=["label"], unique=False,
                 postgres={"method": "gin", "opclass": ["gin_trgm_ops"]}),
        mt.Index(name="ix_b", columns=["id"], unique=False, postgres=None),
        mt.Index(name="ix_c", columns=["label"], unique=False,
                 postgres={"method": "btree", "opclass": [None]}),
    ]
    desired_indexes = [
        mt.Index(name="ix_a", columns=["label"], unique=False,
                 postgres={"method": "GIN", "opclass": ["gin_trgm_ops"]}),
        mt.Index(name="ix_b", columns=["id"], unique=False,
                 postgres={"method": "btree", "opclass": [None]}),
        mt.Index(name="ix_c", columns=["label"], unique=False,
                 postgres={"method": "gist", "opclass": ["gist_trgm_ops"]}),
    ]

    entity = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=columns(),
        indexes=desired_indexes,
        original_file_path="models/t.yml",
    )
    table = mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        schema="core",
        columns=columns(),
        indexes=catalog_indexes,
        original_file_path=None,
    )

    manifest = _manifest(mt, {"entity.shop.t": entity}, "shop")
    catalog = _manifest(mt, {"table.core.t": table}, None)
    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    index_changes = [
        c for c in changes
        if field(c, "kind") in ("add_index", "drop_index")
        or field(c, "constraint_kind") == "index"
    ]
    got = [(field(c, "kind"), field(c, "constraint")) for c in index_changes]
    assert sorted(got) == [("add_index", "ix_c"), ("drop_index", "ix_c")], got

    for c in index_changes:
        assert field(c, "relation_key") == "core.t"

    add = [c for c in index_changes if field(c, "kind") == "add_index"][0]
    detail = field(add, "detail")
    assert field(detail, "rebuild") == "index"