# hotdocs-criterion: sha256:b9af14c64cb54e2504d908bb66ebd125e9baaefcaf9a2c5159c47975ae35f551
import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import migration_planner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    here = Path(migration_planner.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    for p in here.parents:
        cand = p / "gen"
        if (cand / "dialect-core").is_dir():
            return cand
    raise RuntimeError("no gen directory found above " + str(here))


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


_CACHE = {}


def _deps():
    if "dc" not in _CACHE:
        _CACHE["dc"] = _load_dep("dialect-core")
        _CACHE["mt"] = _load_dep("manifest-types")
    return _CACHE["dc"], _CACHE["mt"]


def _base_caps(dc):
    caps = getattr(dc.BaseDialect, "capabilities", None)
    if not dataclasses.is_dataclass(caps):
        caps = dc.BaseDialect().capabilities
    return caps


def _make_dialect(dial_name, overrides, extra_methods=None):
    dc, _ = _deps()
    caps = dataclasses.replace(_base_caps(dc), dialect=dial_name, **overrides)

    def _get_caps(self):
        return caps

    def _set_ignored(self, value):
        pass

    def _get_name(self):
        return dial_name

    def _get_variant(self):
        return None

    ns = {
        "capabilities": property(_get_caps, _set_ignored),
        "name": property(_get_name, _set_ignored),
        "variant": property(_get_variant, _set_ignored),
    }
    if extra_methods:
        ns.update(extra_methods)
    return type(dial_name.capitalize(), (dc.BaseDialect,), ns)


def Nv():
    return _make_dialect("nv", {"not_valid": True})()


def Dx():
    return _make_dialect("dx", {"index_blocks_alter": True})()


def Lake():
    dc, _ = _deps()

    def drop_constraint(self, n, kind, name):
        raise dc.UnsupportedOperation("drop_constraint is not supported on lake")

    return _make_dialect("lake", {"constraint_names": False}, {"drop_constraint": drop_constraint})()


def col(name, type_, nullable=True, accepted_values=None):
    _, mt = _deps()
    return mt.Column(name=name, type=type_, nullable=nullable, accepted_values=accepted_values)


def entity(columns, checks=None, unique_keys=None, indexes=None):
    _, mt = _deps()
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        columns=columns,
        primary_key=None,
        unique_keys=unique_keys or [],
        foreign_keys=[],
        checks=checks or [],
        indexes=indexes or [],
        original_file_path="models/t.yml",
    )


def table(columns, checks=None, unique_keys=None, indexes=None):
    _, mt = _deps()
    return mt.Node(
        unique_id="table.core.t",
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        columns=columns,
        primary_key=None,
        unique_keys=unique_keys or [],
        foreign_keys=[],
        checks=checks or [],
        indexes=indexes or [],
        original_file_path=None,
    )


def manifest(node, defaults=None):
    _, mt = _deps()
    d = {"enforcement": "auto", "strict_constraints": False}
    if defaults:
        d.update(defaults)
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults=d,
        nodes={node.unique_id: node},
    )


def catalog(node):
    _, mt = _deps()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def steps_of(p):
    return list(field(p, "steps"))


def find(steps, kind, needle):
    found = [s for s in steps if field(s, "kind") == kind and needle in field(s, "sql")]
    assert found, "no " + kind + " step for " + needle + ": " + repr(
        [(field(s, "kind"), field(s, "sql")) for s in steps]
    )
    return found


def test_not_valid_check_and_unique_key():
    _, mt = _deps()
    cat = catalog(table([col("a", "integer")]))
    man = manifest(
        entity(
            [col("a", "integer")],
            checks=[mt.Check(name="ck_t_a", expression="a > 0")],
            unique_keys=[mt.KeyConstraint(name="uq_t_a", columns=["a"])],
        ),
        defaults={"constraint_validation": "deferred"},
    )
    p = migration_planner.plan(man, cat, Nv())
    steps = steps_of(p)

    for s in find(steps, "add_constraint", "ck_t_a"):
        assert field(s, "sql").endswith(" NOT VALID")
        assert field(s, "can_be_refused") is False

    for s in find(steps, "add_constraint", "uq_t_a"):
        assert field(s, "can_be_refused") is True

    for s in find(steps, "validate_constraint", "ck_t_a"):
        assert field(s, "can_be_refused") is True


def _lake_plan(values):
    _, mt = _deps()
    cat = catalog(
        table(
            [col("id", "integer"), col("kind", "string")],
            checks=[mt.Check(name="t_kind_check", expression="(kind IN ('a', 'b'))")],
        )
    )
    man = manifest(entity([col("id", "integer"), col("kind", "string", accepted_values=values)]))
    return migration_planner.plan(man, cat, Lake())


def test_lake_widening_rebuild_is_safe_and_not_refusable():
    steps = steps_of(_lake_plan(["a", "b", "c"]))
    assert steps
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "safe"
        assert field(s, "can_be_refused") is False


def test_lake_narrowing_rebuild_is_destructive_and_refusable():
    steps = steps_of(_lake_plan(["a", "c"]))
    assert steps
    for s in steps:
        assert field(s, "kind") == "rebuild_table"
        assert field(s, "classification") == "destructive"
        assert field(s, "can_be_refused") is True


def test_index_blocks_alter_unique_indexes():
    _, mt = _deps()
    cat = catalog(
        table(
            [col("id", "integer"), col("x", "integer")],
            indexes=[mt.Index(name="ux_t_x", columns=["x"], unique=True)],
        )
    )
    man = manifest(
        entity(
            [col("id", "integer", nullable=False), col("x", "integer")],
            indexes=[
                mt.Index(name="ux_t_x", columns=["x"], unique=True),
                mt.Index(name="ux_t_id", columns=["id"], unique=True),
            ],
        )
    )
    p = migration_planner.plan(man, cat, Dx())
    steps = steps_of(p)

    nullable = [s for s in steps if field(s, "kind") == "alter_column_nullable"]
    assert nullable
    for s in nullable:
        assert field(s, "can_be_refused") is True

    for s in find(steps, "add_index", "ux_t_id"):
        assert field(s, "can_be_refused") is True

    for s in find(steps, "drop_index", "ux_t_x"):
        assert field(s, "can_be_refused") is False
    for s in find(steps, "add_index", "ux_t_x"):
        assert field(s, "can_be_refused") is False