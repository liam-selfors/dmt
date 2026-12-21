# hotdocs-criterion: sha256:6c133dc693372a0f6bb26ae128b578cd9c0053d6486864de91df3933b93a7eb3
"""AC-DIFF-015: checks matched by equivalent expression when constraint_names is false.

The quarter check is equivalent (identifier quoting and enclosing parentheses
are ignored), so it gives no change. The label check is not, because the double
quotes inside the desired string literal are kept, so it gives add_constraint
for the desired check and drop_constraint for the catalog's check.
"""

import dataclasses
import importlib.util
import os
import sys
from pathlib import Path

import diff_engine


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(diff_engine.__file__).resolve().parents if p.name == "gen")


def _dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


QUARTER_DESIRED = "quarter IN (1, 2, 3, 4)"
LABEL_DESIRED = "label <> 'say \"hi\"'"
QUARTER_CATALOG = "(\"quarter\" IN (1, 2, 3, 4))"
LABEL_CATALOG = "(label <> 'say hi')"


def _build():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")

    dialect = dc.BaseDialect()
    caps = dialect.capabilities
    if isinstance(caps, dict):
        caps = dict(caps)
        caps["constraint_names"] = False
    else:
        caps = dataclasses.replace(caps, constraint_names=False)
    dialect.capabilities = caps

    def physical(logical):
        return dialect.normalize_physical(dialect.render_type(logical))

    uid = "entity.shop.dim_date"
    entity = mt.Node(
        unique_id=uid,
        resource_type="entity",
        package="shop",
        name="dim_date",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="quarter", type="integer", nullable=False),
            mt.Column(name="label", type="string", nullable=False),
        ],
        checks=[
            mt.Check(name="ck_dim_date_quarter", expression=QUARTER_DESIRED, enforcement="native"),
            mt.Check(name="ck_dim_date_label", expression=LABEL_DESIRED, enforcement="native"),
        ],
        original_file_path="models/dim_date.yml",
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={uid: entity},
    )

    table = mt.Node(
        unique_id="table.core.dim_date",
        resource_type="table",
        package=None,
        name="dim_date",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="quarter", type="integer", nullable=False,
                      meta={"physical_type": physical("integer")}),
            mt.Column(name="label", type="string", nullable=False,
                      meta={"physical_type": physical("string")}),
        ],
        checks=[
            mt.Check(name="dim_date_quarter_check", expression=QUARTER_CATALOG),
            mt.Check(name="dim_date_label_check", expression=LABEL_CATALOG),
        ],
        original_file_path=None,
    )
    catalog = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="postgres",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.dim_date": table},
    )

    modes = {uid: {"ck_dim_date_quarter": "native", "ck_dim_date_label": "native"}}
    return manifest, catalog, dialect, modes


def _constraint_changes(change_set):
    kinds = {"add_constraint", "drop_constraint", "validate_constraint"}
    return [c for c in field(change_set, "changes") if field(c, "kind") in kinds]


def test_ac_diff_015_check_matched_by_expression_keeps_quotes_in_literals():
    manifest, catalog, dialect, modes = _build()

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = _constraint_changes(result)

    adds = [c for c in changes if field(c, "kind") == "add_constraint"]
    drops = [c for c in changes if field(c, "kind") == "drop_constraint"]
    others = [c for c in changes if field(c, "kind") not in ("add_constraint", "drop_constraint")]

    assert others == [], others

    # The label check: add the desired check, drop the catalog's label check.
    assert len(adds) == 1, adds
    add = adds[0]
    assert field(add, "constraint_kind") == "check"
    add_detail = field(add, "detail")
    assert add_detail["expression"] == LABEL_DESIRED
    assert add_detail["mode"] == "native"

    assert len(drops) == 1, drops
    drop = drops[0]
    assert field(drop, "constraint_kind") == "check"
    drop_detail = field(drop, "detail")
    assert drop_detail["name"] == "dim_date_label_check"
    assert drop_detail["expression"] == LABEL_CATALOG

    # The quarter check gives no change at all.
    for c in changes:
        detail = field(c, "detail") or {}
        assert detail.get("name") != "dim_date_quarter_check"
        assert detail.get("expression") not in (QUARTER_DESIRED, QUARTER_CATALOG)