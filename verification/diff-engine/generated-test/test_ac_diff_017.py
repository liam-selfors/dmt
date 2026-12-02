# hotdocs-criterion: sha256:18c5f3e1bea4b678113c9b1a801c156981a2663e511d10eff96949d56abf4008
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


_CACHE = {}


def _gen_dir():
    if "gen" in _CACHE:
        return _CACHE["gen"]
    here = Path(diff_engine.__file__).resolve()
    found = None
    for p in here.parents:
        if p.name == "gen":
            found = p
            break
    if found is None:
        for p in list(here.parents) + [Path.cwd()]:
            cand = p / "gen"
            if (cand / "manifest-types").is_dir():
                found = cand
                break
    assert found is not None, "cannot locate gen directory"
    _CACHE["gen"] = found
    return found


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    return flat if flat.is_file() else base / module_name / "__init__.py"


def _load_dep(slug):
    if slug in _CACHE:
        return _CACHE[slug]
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    mod = None
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                mod = existing
        except OSError:
            mod = None
    if mod is None:
        mod = load_module(str(path), module_name)
    _CACHE[slug] = mod
    return mod


def _mt():
    return _load_dep("manifest-types")


def _dc():
    return _load_dep("dialect-core")


UID = "entity.p.t"
CAT_UID = "table.core.t"


def _columns():
    mt = _mt()
    return [
        mt.Column(name="id", type="integer", nullable=False),
        mt.Column(name="hours", type="integer", nullable=True),
    ]


def _cat_columns():
    mt = _mt()
    return [
        mt.Column(name="id", type="integer", nullable=False,
                  meta={"physical_type": "INTEGER"}),
        mt.Column(name="hours", type="integer", nullable=True,
                  meta={"physical_type": "INTEGER"}),
    ]


def _entity(checks, pk=True):
    mt = _mt()
    return mt.Node(
        unique_id=UID,
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="core",
        columns=_columns(),
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="native") if pk else None,
        checks=checks,
        original_file_path="models/t.yml",
    )


def _cat_node(pk_name, checks):
    mt = _mt()
    return mt.Node(
        unique_id=CAT_UID,
        resource_type="table",
        package=None,
        name="t",
        database=None,
        schema="core",
        columns=_cat_columns(),
        primary_key=mt.KeyConstraint(name=pk_name, columns=["id"]) if pk_name else None,
        checks=checks,
        original_file_path=None,
    )


def _manifest(node, project_name="p"):
    mt = _mt()
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={node.unique_id: node},
    )


def _catalog(node):
    return _manifest(node, project_name=None)


def _dialect(constraint_names):
    d = _dc().BaseDialect()
    caps = d.capabilities
    if dataclasses.is_dataclass(caps):
        d.capabilities = dataclasses.replace(caps, constraint_names=constraint_names)
    elif isinstance(caps, dict):
        new_caps = dict(caps)
        new_caps["constraint_names"] = constraint_names
        d.capabilities = new_caps
    else:
        setattr(caps, "constraint_names", constraint_names)
    return d


def _is_check_change(c):
    if field(c, "kind") not in ("add_constraint", "drop_constraint"):
        return False
    msg = field(c, "message") or ""
    return (field(c, "constraint_kind") == "check"
            or msg.startswith("add check ") or msg.startswith("drop check "))


def test_check_changes_with_generated_names():
    mt = _mt()
    manifest = _manifest(_entity([
        mt.Check(name="ck_t_hours", expression="hours > 0 and hours <= 20", enforcement="native"),
    ]))
    catalog = _catalog(_cat_node("t_pkey", [
        mt.Check(name="t_hours_check", expression="((hours > 0) AND (hours <= 24))"),
    ]))
    modes = {UID: {"pk_t": "native", "ck_t_hours": "native"}}
    cs = diff_engine.diff(manifest, catalog, _dialect(False), modes, previous=manifest)
    changes = [c for c in field(cs, "changes") if _is_check_change(c)]
    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]
    assert len(adds) == 1 and len(drops) == 1, changes
    add = adds[0]
    assert field(add, "constraint") == "ck_t_hours"
    assert field(add, "detail") == {"mode": "native", "expression": "hours > 0 and hours <= 20"}
    assert field(add, "message") == "add check ck_t_hours on core.t: hours > 0 and hours <= 20"
    drop = drops[0]
    assert field(drop, "detail") == {"name": "t_hours_check",
                                     "expression": "((hours > 0) AND (hours <= 24))"}
    assert field(drop, "message") == "drop check t_hours_check on core.t: ((hours > 0) AND (hours <= 24))"


def test_check_changed_expression_with_kept_names():
    mt = _mt()
    manifest = _manifest(_entity([
        mt.Check(name="ck_t_hours", expression="hours <= 20", enforcement="native"),
    ]))
    previous = _manifest(_entity([
        mt.Check(name="ck_t_hours", expression="hours <= 24", enforcement="native"),
    ]))
    catalog = _catalog(_cat_node("pk_t", [
        mt.Check(name="ck_t_hours", expression="(hours <= 24)"),
    ]))
    modes = {UID: {"pk_t": "native", "ck_t_hours": "native"}}
    cs = diff_engine.diff(manifest, catalog, _dialect(True), modes, previous=previous)
    changes = field(cs, "changes")
    assert [field(c, "kind") for c in changes] == ["drop_constraint", "add_constraint"], changes
    assert field(changes[0], "message") == "drop check ck_t_hours on core.t: (hours <= 24)"
    assert field(changes[1], "message") == "add check ck_t_hours on core.t: hours <= 20"


def test_primary_key_add_message_has_no_expression():
    manifest = _manifest(_entity([]))
    catalog = _catalog(_cat_node(None, []))
    modes = {UID: {"pk_t": "native"}}
    cs = diff_engine.diff(manifest, catalog, _dialect(True), modes, previous=manifest)
    adds = [c for c in field(cs, "changes")
            if field(c, "kind") == "add_constraint" and field(c, "constraint") == "pk_t"]
    assert len(adds) == 1, field(cs, "changes")
    assert field(adds[0], "message") == "add primary_key pk_t on core.t"
    assert field(adds[0], "detail") == {"mode": "native"}