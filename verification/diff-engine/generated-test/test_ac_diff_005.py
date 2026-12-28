# hotdocs-criterion: sha256:e471554b8ef830ec2a65fb56828e77e6f05839388264561290d20081cae1f264
import dataclasses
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


def _gen_dirs():
    dirs = []
    for start in (Path(diff_engine.__file__).resolve(), Path(__file__).resolve(), Path.cwd().resolve()):
        for p in [start] + list(start.parents):
            if p.name == "gen" and p.is_dir() and p not in dirs:
                dirs.append(p)
            cand = p / "gen"
            if cand.is_dir() and cand not in dirs:
                dirs.append(cand)
    return dirs


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    for gen in _gen_dirs():
        for s in (slug, "comp-" + slug):
            base = gen / s
            flat = base / (module_name + ".py")
            if flat.is_file():
                return flat, module_name
            pkg = base / module_name / "__init__.py"
            if pkg.is_file():
                return pkg, module_name
    raise RuntimeError("cannot locate dependency " + slug)


def load_dependency(slug):
    path, module_name = _dependency_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fake_dialect(dc):
    class FakeDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            base_caps = getattr(dc.BaseDialect, "capabilities", None)
            if base_caps is None or isinstance(base_caps, property):
                base_caps = self.capabilities
            self.capabilities = dataclasses.replace(
                base_caps, dialect="duckdb", comments=True
            )

    return FakeDialect()


def make_manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def make_node(mt, unique_id, resource_type, package, description, columns, original_file_path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description=description,
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def make_column(mt, name, nullable, default, identity, description):
    return mt.Column(
        name=name,
        type="integer",
        nullable=nullable,
        default=default,
        identity=identity,
        description=description,
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def test_ac_diff_005_nullable_comments_default_case_identity_warning():
    mt = load_dependency("manifest-types")
    dc = load_dependency("dialect-core")

    desired_x = make_column(mt, "x", False, "'A'", False, "X col")
    desired_y = make_column(mt, "y", True, None, True, "")
    entity = make_node(
        mt, "entity.shop.t", "entity", "shop", "T2", [desired_x, desired_y], "models/t.yml"
    )
    manifest = make_manifest(mt, {"entity.shop.t": entity}, "shop")

    catalog_x = make_column(mt, "x", True, "'a'", False, "")
    catalog_x.default_printed = "'a'"
    catalog_y = make_column(mt, "y", True, None, False, "")
    table = make_node(
        mt, "table.core.t", "table", None, "T", [catalog_x, catalog_y], None
    )
    catalog = make_manifest(mt, {"table.core.t": table}, None)

    dialect = make_fake_dialect(dc)
    modes = {"entity.shop.t": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)

    changes = list(field(result, "changes"))
    warnings = list(field(result, "warnings"))

    def kind(c):
        return field(c, "kind")

    nullable_changes = [
        c for c in changes if kind(c) == "alter_column_nullable" and field(c, "column") == "x"
    ]
    assert len(nullable_changes) == 1, changes
    assert field(nullable_changes[0], "detail")["nullable"] is False

    column_comment = [
        c for c in changes if kind(c) == "alter_column_comment" and field(c, "column") == "x"
    ]
    assert len(column_comment) == 1, changes

    table_comment = [c for c in changes if kind(c) == "alter_table_comment"]
    assert len(table_comment) == 1, changes
    assert field(table_comment[0], "relation_key") == "core.t"

    assert not [c for c in changes if kind(c) == "alter_column_default"], changes

    assert not [c for c in changes if field(c, "column") == "y"], changes

    assert any("cannot change identity of core.t.y" in w for w in warnings), warnings