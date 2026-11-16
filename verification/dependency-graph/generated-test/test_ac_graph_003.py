import dependency_graph

import importlib.util
import sys
from pathlib import Path


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = Path(dependency_graph.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            return parent.parent
    raise RuntimeError("no gen directory above module under test")


def _load_manifest_types():
    root = _tool_root()
    base = root / "gen" / "manifest-types"
    flat = base / "manifest_types.py"
    pkg = base / "manifest_types" / "__init__.py"
    module_name = "manifest_types"
    if flat.exists():
        spec = importlib.util.spec_from_file_location(module_name, str(flat))
    elif pkg.exists():
        spec = importlib.util.spec_from_file_location(
            module_name, str(pkg), submodule_search_locations=[str(pkg.parent)]
        )
    else:
        raise RuntimeError("manifest-types not found under %s" % base)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _node(mt, name, refs):
    uid = "entity.s." + name
    fks = []
    for i, ref in enumerate(refs):
        fks.append(
            mt.ForeignKey(
                name="fk_%s_%d" % (name, i),
                columns=["ref_%d" % i],
                ref_unique_id="entity.s." + ref,
                referenced_columns=["id"],
            )
        )
    columns = [mt.Column(name="id", type="bigint", nullable=False)]
    for i in range(len(refs)):
        columns.append(mt.Column(name="ref_%d" % i, type="bigint"))
    return uid, mt.Node(
        unique_id=uid,
        resource_type="entity",
        package="s",
        name=name,
        schema="s",
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_" + name, columns=["id"]),
        foreign_keys=fks,
        original_file_path="models/%s.yml" % name,
    )


def _as_uid(item):
    if isinstance(item, str):
        return item
    return field(item, "unique_id")


def test_ac_graph_003_cycle_members_placed_consecutively():
    mt = _load_manifest_types()
    spec = {
        "x": ["y", "z"],
        "y": ["x"],
        "z": [],
        "w": ["x"],
        "v": ["v"],
    }
    nodes = {}
    for name, refs in spec.items():
        uid, node = _node(mt, name, refs)
        nodes[uid] = node

    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="s",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes=nodes,
    )

    order = dependency_graph.deploy_order(manifest)
    dependency_graph.cyclic_foreign_keys(manifest)

    assert [_as_uid(u) for u in order] == [
        "entity.s.v",
        "entity.s.z",
        "entity.s.x",
        "entity.s.y",
        "entity.s.w",
    ]