# hotdocs-criterion: sha256:f1aeb5164f9e6725105a08a4afd61fa68bd491ce3762e8aaef932b496c98a81e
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_gen_dirs():
    dirs = []
    try:
        mp_file = Path(migration_planner.__file__).resolve()
        for p in mp_file.parents:
            if p.name == "gen":
                dirs.append(p)
        for p in mp_file.parents:
            dirs.append(p / "gen")
    except Exception:
        pass
    try:
        here = Path(__file__).resolve()
        for p in here.parents:
            dirs.append(p / "gen")
    except Exception:
        pass
    dirs.append(Path(os.getcwd()).resolve() / "gen")
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    for g in _candidate_gen_dirs():
        base = g / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    path = _dep_path(slug)
    assert path is not None, "cannot locate dependency " + slug
    return load_module(str(path), module_name)


def _deps():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    return mt, dc


def _dialect(dc):
    class IndexDialect(dc.BaseDialect):
        def drop_index(self, n, name):
            return ["DROP INDEX " + name + " ON " + self.relation(n)]

    return IndexDialect()


def _column(mt, name, catalog):
    c = mt.Column(name=name, type="integer", nullable=True)
    if catalog:
        c.meta = {"physical_type": "INTEGER"}
    return c


def _catalog(mt):
    node = mt.Node(
        unique_id="table.core.old_t",
        resource_type="table",
        package=None,
        name="old_t",
        database=None,
        schema="core",
        meta={},
        columns=[_column(mt, "id", True), _column(mt, "code", True)],
        indexes=[mt.Index(name="ix_t", columns=["id"], unique=False)],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.old_t": node},
    )


def _manifest(mt, with_index):
    indexes = [mt.Index(name="ix_t", columns=["code"], unique=False)] if with_index else []
    node = mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        meta={},
        columns=[_column(mt, "id", False), _column(mt, "code", False)],
        indexes=indexes,
        renamed_from="old_t",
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


def _sql(step):
    s = field(step, "sql")
    if isinstance(s, (list, tuple)):
        assert len(s) == 1, s
        return s[0]
    return s


def _summary(steps):
    return [(field(s, "kind"), field(s, "phase"), _sql(s)) for s in steps]


def test_ac_plan_027_replaced_index_dropped_by_catalog_name_before_rename():
    mt, dc = _deps()
    p = migration_planner.plan(_manifest(mt, True), _catalog(mt), _dialect(dc))
    steps = list(field(p, "steps"))
    info = _summary(steps)

    drops = [i for i, s in enumerate(steps) if field(s, "kind") == "drop_index"]
    renames = [i for i, s in enumerate(steps) if field(s, "kind") == "rename_table"]
    adds = [i for i, s in enumerate(steps) if field(s, "kind") == "add_index"]
    assert len(drops) == 1, info
    assert len(renames) == 1, info
    assert len(adds) == 1, info
    assert drops[0] < renames[0] < adds[0], info

    d = steps[drops[0]]
    assert field(d, "phase") == "drop_constraint", info
    assert _sql(d) == "DROP INDEX ix_t ON core.old_t", info
    assert field(steps[renames[0]], "phase") == "rename", info
    assert field(steps[adds[0]], "phase") == "index", info

    relevant = [k for k, _, _ in info if k in ("drop_index", "rename_table", "add_index")]
    assert relevant == ["drop_index", "rename_table", "add_index"], info


def test_ac_plan_027_unreplaced_index_dropped_after_rename_by_new_name():
    mt, dc = _deps()
    p = migration_planner.plan(_manifest(mt, False), _catalog(mt), _dialect(dc))
    steps = list(field(p, "steps"))
    info = _summary(steps)

    drops = [i for i, s in enumerate(steps) if field(s, "kind") == "drop_index"]
    renames = [i for i, s in enumerate(steps) if field(s, "kind") == "rename_table"]
    assert len(drops) == 1, info
    assert len(renames) == 1, info

    d = steps[drops[0]]
    assert field(d, "phase") == "drop", info
    assert drops[0] > renames[0], info
    assert field(steps[renames[0]], "phase") == "rename", info
    assert _sql(d) == "DROP INDEX ix_t ON core.t", info