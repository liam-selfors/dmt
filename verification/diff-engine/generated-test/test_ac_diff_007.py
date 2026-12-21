# hotdocs-criterion: sha256:d640ec7b2f6a70a459d863a64cb162c6be80cd92533766a626965ac9d26fe87e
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


def _dep_path(gen, slug):
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _gen_dirs():
    here = Path(diff_engine.__file__).resolve()
    out = []
    for p in here.parents:
        if p.name == "gen":
            out.append(p)
        cand = p / "gen"
        if cand.is_dir():
            out.append(cand)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        out.append(cwd_gen)
    return out


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    path = None
    for gen in _gen_dirs():
        path = _dep_path(gen, slug)
        if path is not None:
            break
    assert path is not None, "cannot locate dependency " + repr(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UID = "entity.shop.t"
TABLE_UID = "table.core.t"


def _column(mt, meta):
    return mt.Column(
        name="amount",
        type="decimal(10,2)",
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta=meta,
        renamed_from=None,
    )


def _node(mt, unique_id, resource_type, package, check_name, expression, column_meta, path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[_column(mt, column_meta)],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[mt.Check(name=check_name, expression=expression, enforcement="auto")],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=path,
    )


def _entity(mt, check_name, expression):
    return _node(mt, UID, "entity", "shop", check_name, expression, {}, "models/t.yml")


def _table(mt, check_name, expression):
    return _node(mt, TABLE_UID, "table", None, check_name, expression,
                 {"physical_type": "DECIMAL(10,2)"}, None)


def _manifest(mt, node, adapter_type, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type=adapter_type,
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={field(node, "unique_id"): node},
    )


def _constraint_changes(changeset):
    out = []
    for ch in field(changeset, "changes"):
        if field(ch, "kind") in ("drop_constraint", "add_constraint", "validate_constraint"):
            out.append(ch)
    return out


def _dialect(dc, constraint_names):
    d = dc.BaseDialect()
    d.capabilities = dataclasses.replace(d.capabilities, constraint_names=constraint_names)
    return d


def test_ac_diff_007_check_matching_by_name_and_by_expression():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")

    # First: constraint_names true, matched by name, expression changed.
    d1 = _dialect(dc, True)
    adapter = "postgres"

    desired = _manifest(mt, _entity(mt, "ck_t_1", "amount >= 0"), adapter, "shop")
    previous = _manifest(mt, _entity(mt, "ck_t_1", "amount > 0"), adapter, "shop")
    catalog = _manifest(mt, _table(mt, "ck_t_1", "(amount > 0)"), adapter, None)
    modes = {UID: {"ck_t_1": "native"}}

    cs1 = diff_engine.diff(desired, catalog, d1, modes, previous=previous)
    changes1 = _constraint_changes(cs1)
    kinds1 = [field(c, "kind") for c in changes1]
    assert kinds1 == ["drop_constraint", "add_constraint"], kinds1

    drop, add = changes1
    assert field(drop, "detail")["name"] == "ck_t_1"
    assert field(add, "constraint") == "ck_t_1"
    assert field(add, "detail").get("expression") == "amount >= 0"

    # Second: constraint_names false, matched by equivalent expression.
    d2 = _dialect(dc, False)

    desired2 = _manifest(mt, _entity(mt, "ck_t_1", "amount >= 0"), adapter, "shop")
    catalog2 = _manifest(mt, _table(mt, "t_amount_check", "(amount >= 0)"), adapter, None)

    cs2 = diff_engine.diff(desired2, catalog2, d2, modes)
    changes2 = _constraint_changes(cs2)
    assert changes2 == [], [field(c, "kind") for c in changes2]