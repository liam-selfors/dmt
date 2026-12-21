# hotdocs-criterion: sha256:cfd0f36d0cb08bbbae2f529f86f0756622b8ab437329c36e2ffb6f706497232e
"""AC-PLAN-014: a table that needs a rebuild but whose rebuild also raises
UnsupportedOperation (while dropping the catalog table's foreign keys that
precede the rebuild) makes plan raise PlanError, never UnsupportedOperation."""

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
    here = Path(migration_planner.__file__).resolve()
    paths = []
    for parent in here.parents:
        for base in (parent / "gen" / slug, parent / slug):
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            if flat.is_file():
                paths.append(flat)
            elif pkg.is_file():
                paths.append(pkg)
        if parent.name == "gen":
            base = parent / slug
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            if flat.is_file():
                paths.insert(0, flat)
            elif pkg.is_file():
                paths.insert(0, pkg)
            break
    return paths


def _dependency(slug, required_attr):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and hasattr(existing, required_attr):
        return existing
    paths = _candidate_paths(slug)
    assert paths, "cannot locate dependency " + slug
    path = paths[0]
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _make_dialect(dialect_core):
    class LakeDialect(dialect_core.BaseDialect):
        def __init__(self, *, quoting=False):
            super().__init__(quoting=quoting)
            try:
                self.name = "lake"
            except AttributeError:
                pass
            try:
                self.variant = None
            except AttributeError:
                pass
            caps = self.capabilities
            if dataclasses.is_dataclass(caps):
                new_caps = dataclasses.replace(caps, dialect="lake", alter_type=False)
            else:
                new_caps = caps
                try:
                    new_caps.dialect = "lake"
                    new_caps.alter_type = False
                except AttributeError:
                    new_caps["dialect"] = "lake"
                    new_caps["alter_type"] = False
            self.capabilities = new_caps

        def alter_column_type(self, n, c, *, old=None):
            raise dialect_core.UnsupportedOperation(
                "alter_column_type is not supported on lake"
            )

        def drop_constraint(self, n, kind, name):
            raise dialect_core.UnsupportedOperation(
                "drop_constraint is not supported on lake"
            )

    LakeDialect.name = "lake"
    return LakeDialect()


def _build(manifest_types):
    def column(name, type_text, physical=None):
        meta = {} if physical is None else {"physical_type": physical}
        return manifest_types.Column(name=name, type=type_text, meta=meta)

    def node(unique_id, resource_type, package, name, columns, foreign_keys, path):
        return manifest_types.Node(
            unique_id=unique_id,
            resource_type=resource_type,
            package=package,
            name=name,
            database=None,
            schema="core",
            source_name=None,
            columns=columns,
            foreign_keys=foreign_keys,
            original_file_path=path,
        )

    def manifest(project_name, nodes):
        return manifest_types.Manifest(
            metadata=manifest_types.new_metadata(),
            project_name=project_name,
            target_name="dev",
            adapter_type="duckdb",
            defaults={"enforcement": "auto", "strict_constraints": False},
            nodes={field(n, "unique_id"): n for n in nodes},
        )

    desired = manifest("shop", [
        node("entity.shop.customer", "entity", "shop", "customer",
             [column("id", "integer")], [], "models/customer.yml"),
        node("entity.shop.orders", "entity", "shop", "orders",
             [column("id", "integer"), column("amount", "decimal(12,2)")],
             [manifest_types.ForeignKey(
                 name="fk_o_c", columns=["id"],
                 ref_unique_id="entity.shop.customer", referenced_columns=["id"],
             )],
             "models/orders.yml"),
    ])
    catalog = manifest(None, [
        node("table.core.customer", "table", None, "customer",
             [column("id", "integer", "INTEGER")], [], None),
        node("table.core.orders", "table", None, "orders",
             [column("id", "integer", "INTEGER"),
              column("amount", "decimal(10,2)", "DECIMAL(10,2)")],
             [manifest_types.ForeignKey(
                 name="fk_o_c", columns=["id"],
                 ref_unique_id="table.core.customer", referenced_columns=["id"],
             )],
             None),
    ])
    return desired, catalog


def test_ac_plan_014_failed_rebuild_raises_plan_error():
    manifest_types = _dependency("manifest-types", "Manifest")
    dialect_core = _dependency("dialect-core", "BaseDialect")
    dialect = _make_dialect(dialect_core)
    desired, catalog = _build(manifest_types)

    raised = None
    try:
        migration_planner.plan(desired, catalog, dialect)
    except Exception as exc:  # noqa: BLE001 - we inspect the type below
        raised = exc

    assert raised is not None, "plan did not raise"
    assert type(raised).__name__ != "UnsupportedOperation", (
        "UnsupportedOperation escaped plan: " + repr(raised)
    )
    assert isinstance(raised, migration_planner.PlanError), repr(raised)
    assert list(raised.messages) == [
        "core.orders: cannot rebuild on lake: drop_constraint is not supported on lake"
    ]