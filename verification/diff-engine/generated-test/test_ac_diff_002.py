# hotdocs-criterion: sha256:c67837f5bf27f246b80282ba96cb5c03ab90703b2a608a788f27754bf94688ce
"""AC-DIFF-002: a table of `previous` that the manifest no longer has is
dropped; other unmatched catalog tables are unmanaged; audit tables are
ignored entirely."""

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


def _candidate_paths(slug):
    module_name = slug.replace("-", "_")
    roots = []
    here = Path(diff_engine.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            roots.append(p)
        if (p / "gen").is_dir():
            roots.append(p / "gen")
    cwd_gen = Path(os.getcwd()).resolve() / "gen"
    if cwd_gen.is_dir():
        roots.append(cwd_gen)
    out = []
    for root in roots:
        base = root / slug
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        if flat.is_file():
            out.append(flat)
        elif pkg.is_file():
            out.append(pkg)
    return out


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        return existing
    paths = _candidate_paths(slug)
    assert paths, "cannot locate dependency " + slug
    return load_module(str(paths[0]), module_name)


def _deps():
    mt = _load_dependency("manifest-types")
    dc = _load_dependency("dialect-core")
    return mt, dc


def _make_dialect(dc):
    class FakeDuckDialect(dc.BaseDialect):
        name = "duckdb"
        variant = None

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.capabilities = dataclasses.replace(
                dc.BaseDialect.capabilities, dialect="duckdb"
            )

    return FakeDuckDialect()


def _column(mt, name="id"):
    return mt.Column(
        name=name,
        type="integer",
        nullable=True,
        default=None,
        identity=False,
        description="",
        classification=None,
        tags=[],
        accepted_values=None,
        meta={},
        renamed_from=None,
    )


def _node(mt, unique_id, resource_type, package, name, schema, path):
    return mt.Node(
        unique_id=unique_id,
        resource_type=resource_type,
        package=package,
        name=name,
        database=None,
        schema=schema,
        source_name=None,
        description="",
        subject_area=None,
        tags=[],
        owner=None,
        meta={},
        columns=[_column(mt)],
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=path,
    )


def _entity(mt, name, schema="core"):
    return _node(
        mt, "entity.shop." + name, "entity", "shop", name, schema,
        "models/" + name + ".yml",
    )


def _table(mt, name, schema="core"):
    return _node(
        mt, "table." + schema + "." + name, "table", None, name, schema, None
    )


def _manifest(mt, nodes, project_name="shop"):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )


def _mentions_audit(text):
    t = str(text)
    return "dmt_audit" in t or "dmt_deploy_lock" in t


def test_ac_diff_002_drop_previous_unmanaged_rest_ignore_audit():
    mt, dc = _deps()
    previous = _manifest(mt, [_entity(mt, "old_orders")])
    catalog = _manifest(
        mt,
        [
            _table(mt, "old_orders"),
            _table(mt, "legacy"),
            _table(mt, "dmt_audit"),
            _table(mt, "dmt_deploy_lock"),
        ],
        project_name=None,
    )
    manifest = _manifest(mt, [])

    result = diff_engine.diff(
        manifest, catalog, _make_dialect(dc), {}, previous=previous
    )

    changes = list(field(result, "changes"))
    drops = [c for c in changes if field(c, "kind") == "drop_table"]
    assert len(drops) == 1, changes
    drop = drops[0]
    assert field(drop, "relation_key") == "core.old_orders"
    assert field(drop, "classification") == "destructive"

    # Nothing else changes: the manifest has no entities.
    assert len(changes) == 1, changes

    assert list(field(result, "unmanaged")) == ["core.legacy"]

    for c in changes:
        for name in (
            "unique_id",
            "relation_key",
            "column",
            "constraint",
            "detail",
            "message",
        ):
            assert not _mentions_audit(field(c, name)), c
    for entry in field(result, "unmanaged"):
        assert not _mentions_audit(entry)
    for w in field(result, "warnings"):
        assert not _mentions_audit(w)