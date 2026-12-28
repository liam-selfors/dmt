# hotdocs-criterion: sha256:20114fcea6540487f57bc29957b27fad07cc6b450051eca951c4e2469896f437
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
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in [Path.cwd()] + list(Path.cwd().parents):
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    try:
        for p in Path(__file__).resolve().parents:
            if p.name == "gen":
                dirs.append(p)
            if (p / "gen").is_dir():
                dirs.append(p / "gen")
    except Exception:
        pass
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def _dep(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    for gen in _candidate_gen_dirs():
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
    for mod in list(sys.modules.values()):
        if mod is not None and hasattr(mod, required_attr) and module_name in getattr(mod, "__name__", ""):
            return mod
    raise RuntimeError("cannot locate dependency " + slug)


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_diff_012_changes_sorted_and_messages_name_relation():
    mt = _dep("manifest-types", "Manifest")
    dc = _dep("dialect-core", "BaseDialect")

    class FakeDuckDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

    entity_a = mt.Node(
        unique_id="entity.shop.a",
        resource_type="entity",
        package="shop",
        name="a",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer"),
            mt.Column(name="z", type="integer"),
        ],
        unique_keys=[mt.KeyConstraint(name="uq_a_id", columns=["id"])],
        original_file_path="models/a.yml",
    )
    entity_b = mt.Node(
        unique_id="entity.shop.b",
        resource_type="entity",
        package="shop",
        name="b",
        schema="core",
        columns=[mt.Column(name="id", type="integer")],
        original_file_path="models/b.yml",
    )
    manifest = _manifest(mt, {"entity.shop.a": entity_a, "entity.shop.b": entity_b}, "shop")

    table_a = mt.Node(
        unique_id="table.core.a",
        resource_type="table",
        package=None,
        name="a",
        schema="core",
        columns=[
            mt.Column(name="id", type="integer"),
            mt.Column(name="a", type="integer"),
        ],
        original_file_path=None,
    )
    catalog = _manifest(mt, {"table.core.a": table_a}, None)

    modes = {"entity.shop.a": {"uq_a_id": "native"}, "entity.shop.b": {}}

    result = diff_engine.diff(manifest, catalog, FakeDuckDialect(), modes)
    changes = list(field(result, "changes"))

    summary = [(field(c, "relation_key"), field(c, "kind")) for c in changes]
    assert summary == [
        ("core.a", "add_column"),
        ("core.a", "drop_column"),
        ("core.a", "add_constraint"),
        ("core.b", "create_table"),
    ], summary

    assert field(changes[0], "column") == "z"
    assert field(changes[1], "column") == "a"
    assert field(changes[2], "constraint") == "uq_a_id"
    assert field(changes[3], "unique_id") == "entity.shop.b"

    for c in changes:
        msg = field(c, "message")
        assert field(c, "relation_key") in msg, msg
        col = field(c, "column")
        if col is not None:
            assert col in msg, msg
        con = field(c, "constraint")
        if con is not None:
            assert con in msg, msg