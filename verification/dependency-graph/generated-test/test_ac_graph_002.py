# hotdocs-criterion: sha256:f786fb47c93519ac60dada3d173f6e7d08316a86cb409041ed605f9388e4fbf6
import importlib.util
import sys
from pathlib import Path

import dependency_graph


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _manifest_types():
    gen = next(
        p for p in Path(dependency_graph.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


def _fk(mt, name, ref_unique_id):
    return mt.ForeignKey(
        name=name,
        columns=["ref_id"],
        ref_unique_id=ref_unique_id,
        referenced_columns=["id"],
    )


def _column(mt, name):
    return mt.Column(name=name, type="bigint")


def _entity(mt, name, refs):
    uid = "entity.s." + name
    return mt.Node(
        unique_id=uid,
        resource_type="entity",
        package="s",
        name=name,
        schema="core",
        columns=[_column(mt, "id"), _column(mt, "ref_id")],
        foreign_keys=[
            _fk(mt, "fk_" + name + "_" + str(i), ref) for i, ref in enumerate(refs)
        ],
        original_file_path="models/" + name + ".yml",
    )


def _source(mt):
    return mt.Node(
        unique_id="source.s.erp.t",
        resource_type="source",
        package="s",
        name="t",
        schema="erp",
        source_name="erp",
        columns=[_column(mt, "id")],
        original_file_path="models/sources.yml",
    )


def _uid(item):
    if isinstance(item, str):
        return item
    return field(item, "unique_id")


def test_ac_graph_002_deploy_order_topological_with_smallest_id_tiebreak():
    mt = _manifest_types()
    nodes = [
        _entity(mt, "a", ["entity.s.c"]),
        _entity(mt, "b", []),
        _entity(mt, "c", ["source.s.erp.t"]),
        _entity(mt, "d", ["entity.s.a", "entity.s.b"]),
        _source(mt),
    ]
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="s",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={n.unique_id: n for n in nodes},
    )

    result = dependency_graph.deploy_order(manifest)

    assert [_uid(x) for x in result] == [
        "entity.s.b",
        "entity.s.c",
        "entity.s.a",
        "entity.s.d",
    ]