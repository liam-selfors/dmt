# hotdocs-criterion: sha256:ea6c2f9d4226f135e9c405bd9335653a50b77dcefbe982d564c4a7c1ff63287d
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


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    starts = []
    try:
        starts.append(Path(diff_engine.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path(os.getcwd()).resolve())
    candidates = []
    for start in starts:
        for p in [start] + list(start.parents):
            if p.name == "gen":
                candidates.append(p / slug)
            candidates.append(p / "gen" / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise RuntimeError("dependency not found: " + slug)


def _dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _make_dialect(dc):
    class SnowflakeDialect(dc.BaseDialect):
        name = "snowflake"
        variant = None
        capabilities = dataclasses.replace(
            dc.BaseDialect.capabilities, dialect="snowflake"
        )

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.name = "snowflake"
            self.variant = None
            self.capabilities = dataclasses.replace(
                dc.BaseDialect.capabilities, dialect="snowflake"
            )

    return SnowflakeDialect()


def _col(mt, name, type_text):
    return mt.Column(
        name=name,
        type=type_text,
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


def _node(mt, unique_id, resource_type, package, columns, physical, original_file_path):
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
        columns=columns,
        primary_key=None,
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[],
        physical=physical,
        grants=[],
        renamed_from=None,
        original_file_path=original_file_path,
    )


def _manifest(mt, project_name, nodes):
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=project_name,
        target_name="dev",
        adapter_type="snowflake",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )


def test_ac_diff_011_physical_options_change_rebuilds_only():
    mt = _dep("manifest-types")
    dc = _dep("dialect-core")
    dialect = _make_dialect(dc)

    uid = "entity.shop.t"
    desired = _node(
        mt,
        uid,
        "entity",
        "shop",
        [_col(mt, "a", "integer"), _col(mt, "b", "bigint")],
        {"snowflake": {"cluster_by": ["b"]}, "bigquery": {"x": 1}},
        "models/t.yml",
    )
    prev = _node(
        mt,
        uid,
        "entity",
        "shop",
        [_col(mt, "a", "integer"), _col(mt, "b", "integer")],
        {"snowflake": {"cluster_by": ["a"]}},
        "models/t.yml",
    )
    cat = _node(
        mt,
        "table.core.t",
        "table",
        None,
        [_col(mt, "a", "integer"), _col(mt, "b", "integer")],
        {},
        None,
    )

    manifest = _manifest(mt, "shop", {uid: desired})
    previous = _manifest(mt, "shop", {uid: prev})
    catalog = _manifest(mt, None, {"table.core.t": cat})
    modes = {uid: {}}

    result = diff_engine.diff(manifest, catalog, dialect, modes, previous=previous)
    changes = list(field(result, "changes"))
    for_t = [c for c in changes if field(c, "relation_key") == "core.t"]

    assert len(for_t) == 1, [(field(c, "kind"), field(c, "column")) for c in for_t]
    ch = for_t[0]
    assert field(ch, "kind") == "rebuild_table"
    assert field(ch, "classification") == "destructive"
    assert field(ch, "unique_id") == uid
    detail = field(ch, "detail")
    assert field(detail, "reason") == "physical options changed"