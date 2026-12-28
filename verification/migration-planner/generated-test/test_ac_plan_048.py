# hotdocs-criterion: sha256:dbf89921d1b7d08a3ebcb623998682018116ae0643be78f463d435695e0c2630
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dirs():
    out = []
    try:
        for p in Path(migration_planner.__file__).resolve().parents:
            if p.name == "gen":
                out.append(p)
                break
    except Exception:
        pass
    for p in [Path.cwd().resolve()] + list(Path.cwd().resolve().parents):
        cand = p / "gen"
        if cand.is_dir():
            out.append(cand)
            break
    return out


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        base = gen / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat, module_name
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg, module_name
    raise RuntimeError("cannot find dependency " + slug)


def load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path, module_name = _dep_path(slug)
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _deps():
    return load_dep("manifest-types"), load_dep("dialect-core")


def _lake(dc):
    base_caps = getattr(dc.BaseDialect, "capabilities", None)
    if base_caps is None or not dataclasses.is_dataclass(base_caps):
        base_caps = dc.BaseDialect().capabilities
    caps = dataclasses.replace(base_caps, dialect="lake", constraint_names=False)

    class Lake(dc.BaseDialect):
        name = "lake"
        variant = None
        capabilities = caps

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "lake"
            self.variant = None
            self.capabilities = caps

        def drop_constraint(self, n, kind, name):
            raise dc.UnsupportedOperation("drop_constraint is not supported on lake")

    return Lake()


def _catalog(mt):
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
            mt.Column(name="id", type="integer", nullable=True, meta={"physical_type": "INTEGER"}),
            mt.Column(name="kind", type="string", nullable=True, meta={"physical_type": "VARCHAR"}),
        ],
        primary_key=None,
        checks=[
            mt.Check(name="t_kind_check", expression="(kind IN ('a', 'b'))", enforcement="auto"),
            mt.Check(name="t_id_check", expression="(id > 0)", enforcement="auto"),
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.t": node},
    )


def _manifest(mt, with_id_check):
    checks = []
    if with_id_check:
        checks.append(mt.Check(name="t_id_check", expression="id > 0", enforcement="auto"))
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="id", type="integer", nullable=True),
            mt.Column(name="kind", type="string", nullable=True, accepted_values=["a", "b", "c"]),
        ],
        primary_key=None,
        checks=checks,
        original_file_path="models/t.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.t": node},
    )


def test_ac_plan_048_rebuild_dropping_unreplaced_check_is_destructive():
    mt, dc = _deps()
    p = migration_planner.plan(_manifest(mt, False), _catalog(mt), _lake(dc))
    steps = field(p, "steps")
    assert len(steps) > 0
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "destructive"
    assert field(p, "has_destructive") is True


def test_ac_plan_048_rebuild_with_kept_check_is_safe():
    mt, dc = _deps()
    p = migration_planner.plan(_manifest(mt, True), _catalog(mt), _lake(dc))
    steps = field(p, "steps")
    assert len(steps) > 0
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "safe"