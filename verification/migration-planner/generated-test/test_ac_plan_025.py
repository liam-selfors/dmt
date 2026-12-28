# hotdocs-criterion: sha256:4fdac3afc0f93671cb16086a838840be6592c2ea1b92f4db7da27039b13f514a
"""AC-PLAN-025: rebuilds of tables run in deploy order (R-PLAN-003)."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    starts = [Path(migration_planner.__file__).resolve(), Path.cwd().resolve()]
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen":
                roots.append(p)
            roots.append(p / "gen")
    seen = set()
    for root in roots:
        base = root / slug
        key = str(base)
        if key in seen:
            continue
        seen.add(key)
        flat = base / (module_name + ".py")
        if flat.is_file():
            yield flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            yield pkg


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for path in _candidate_paths(slug):
        return load_module(str(path), module_name)
    raise AssertionError("could not locate dependency " + slug)


def _make_lake(dialect_core):
    caps = dataclasses.replace(
        dialect_core.BaseDialect.capabilities,
        dialect="lake",
        constraint_names=False,
    )

    class Lake(dialect_core.BaseDialect):
        name = "lake"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "lake"
            self.variant = None
            self.capabilities = caps

        def drop_constraint(self, n, kind, name):
            raise dialect_core.UnsupportedOperation(
                "drop_constraint is not supported on lake"
            )

    Lake.capabilities = caps
    return Lake()


def test_ac_plan_025_rebuilds_follow_deploy_order():
    dialect_core = _load_dependency("dialect-core")
    mt = _load_dependency("manifest-types")

    def col(name):
        return mt.Column(name=name, type="integer", nullable=True, default=None)

    def entity(name, columns, primary_key=None, foreign_keys=None):
        return mt.Node(
            unique_id="entity.shop." + name,
            resource_type="entity",
            package="shop",
            name=name,
            database=None,
            schema="core",
            columns=columns,
            primary_key=primary_key,
            foreign_keys=foreign_keys or [],
            original_file_path="models/" + name + ".yml",
        )

    def table(name, columns, primary_key=None, checks=None):
        return mt.Node(
            unique_id="table.core." + name,
            resource_type="table",
            package=None,
            name=name,
            database=None,
            schema="core",
            columns=columns,
            primary_key=primary_key,
            checks=checks or [],
            original_file_path=None,
        )

    def manifest_of(project_name, nodes):
        return mt.Manifest(
            metadata=mt.new_metadata(),
            project_name=project_name,
            target_name="dev",
            adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={n.unique_id: n for n in nodes},
        )

    zeta = entity(
        "zeta",
        [col("id")],
        primary_key=mt.KeyConstraint(name="pk_zeta", columns=["id"], enforcement="auto"),
    )
    alpha = entity(
        "alpha",
        [col("id"), col("zeta_id")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_alpha_zeta",
                columns=["zeta_id"],
                ref_unique_id="entity.shop.zeta",
                referenced_columns=["id"],
            )
        ],
    )
    manifest = manifest_of("shop", [alpha, zeta])

    cat_alpha = table(
        "alpha",
        [col("id"), col("zeta_id")],
        checks=[mt.Check(name="ck_alpha", expression="id > 0", enforcement="auto")],
    )
    cat_zeta = table(
        "zeta",
        [col("id")],
        primary_key=mt.KeyConstraint(name="pk_zeta", columns=["id"], enforcement="auto"),
        checks=[mt.Check(name="ck_zeta", expression="id > 0", enforcement="auto")],
    )
    catalog = manifest_of(None, [cat_alpha, cat_zeta])

    p = migration_planner.plan(manifest, catalog, _make_lake(dialect_core))
    steps = list(field(p, "steps"))

    def positions(uid):
        return [
            i
            for i, s in enumerate(steps)
            if field(s, "kind") == "rebuild_table" and field(s, "unique_id") == uid
        ]

    zeta_pos = positions("entity.shop.zeta")
    alpha_pos = positions("entity.shop.alpha")
    summary = [(field(s, "kind"), field(s, "unique_id")) for s in steps]

    assert zeta_pos, "no rebuild_table step for entity.shop.zeta: " + repr(summary)
    assert alpha_pos, "no rebuild_table step for entity.shop.alpha: " + repr(summary)
    assert max(zeta_pos) < min(alpha_pos), repr(summary)