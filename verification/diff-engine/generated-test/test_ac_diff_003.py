# hotdocs-criterion: sha256:c898e1bcff2c8f3c92af3a47d1fe4fe51eea5da8d2cd595e0442702fbe1461c3
"""AC-DIFF-003: column matching, rename, add (requires_empty_table) and drop."""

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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dirs():
    dirs = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            dirs.append(p)
        cand = p / "gen"
        if cand.is_dir():
            dirs.append(cand)
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    seen = []
    for d in dirs:
        if d not in seen:
            seen.append(d)
    return seen


def _dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    for gen in _gen_dirs():
        for dirname in (slug, "comp-" + slug):
            base = gen / dirname
            flat = base / (module_name + ".py")
            pkg = base / module_name / "__init__.py"
            for path in (flat, pkg):
                if path.is_file():
                    existing = sys.modules.get(module_name)
                    if existing is not None:
                        existing_file = getattr(existing, "__file__", None)
                        if existing_file and os.path.realpath(
                            existing_file
                        ) == os.path.realpath(str(path)):
                            return existing
                    return load_module(str(path), module_name)
    raise AssertionError("dependency not found: " + slug)


def _dialect_class(dc):
    class FakeDuckDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None
        capabilities = dataclasses.replace(
            dc.BaseDialect.capabilities, dialect="duckdb"
        )

    return FakeDuckDialect


def _manifest(mt, nodes, project_name):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def _desired(mt):
    columns = [
        mt.Column(name="id", type="integer"),
        mt.Column(name="Email", type="integer", renamed_from="mail"),
        mt.Column(name="note", type="integer", nullable=False, default=None),
        mt.Column(name="status", type="integer", nullable=False, default="'new'"),
    ]
    node = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=columns,
        original_file_path="models/customer.yml",
    )
    return _manifest(mt, {node.unique_id: node}, "shop")


def _catalog(mt):
    columns = [
        mt.Column(name="ID", type="integer"),
        mt.Column(name="mail", type="integer"),
        mt.Column(name="legacy", type="integer"),
    ]
    node = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        name="customer",
        schema="core",
        columns=columns,
        original_file_path=None,
    )
    return _manifest(mt, {node.unique_id: node}, None)


def test_ac_diff_003_columns_rename_add_drop():
    mt = _dependency("manifest-types")
    dc = _dependency("dialect-core")
    dialect = _dialect_class(dc)()

    manifest = _desired(mt)
    catalog = _catalog(mt)
    modes = {"entity.shop.customer": {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes)
    changes = list(field(result, "changes"))

    summary = [
        (
            field(c, "kind"),
            field(c, "column"),
            field(c, "classification"),
            dict(field(c, "detail")),
        )
        for c in changes
    ]

    expected = [
        ("add_column", "note", "additive", {"requires_empty_table": True}),
        ("add_column", "status", "additive", {"requires_empty_table": False}),
        ("drop_column", "legacy", "destructive", {}),
        ("rename_column", "Email", "safe", {"from": "mail", "to": "Email"}),
    ]
    assert summary == expected, summary

    for c in changes:
        assert field(c, "unique_id") == "entity.shop.customer"
        assert field(c, "relation_key") == "core.customer"

    # nothing for id
    for c in changes:
        col = field(c, "column")
        assert col is None or col.lower() != "id"