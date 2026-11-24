# hotdocs-criterion: sha256:13fee52a1ed0d122b49a213f3c20edb440245b67467ebb5f064bd0608b80cba6
import importlib.util
import sys
from pathlib import Path

import catalog_introspector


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
        p for p in Path(catalog_introspector.__file__).resolve().parents
        if p.name == "gen"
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


def _build_catalog(mt):
    column_id = mt.Column(name="id", type="bigint", nullable=False)
    column_name = mt.Column(name="label", type="string(20)", nullable=True,
                            description="a label")
    node = mt.Node(
        unique_id="table.main.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="main",
        source_name=None,
        description="",
        columns=[column_id, column_name],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.main.orders": node},
    )


def test_ac_intro_003_write_catalog_round_trips_through_read_manifest(tmp_path):
    mt = _manifest_types()
    catalog = _build_catalog(mt)
    expected = mt.manifest_to_dict(catalog)

    target = tmp_path / "target"
    target.mkdir()

    result = catalog_introspector.write_catalog(catalog, str(target))
    assert result is None

    catalog_path = target / "catalog.json"
    assert catalog_path.is_file()

    read_back = mt.read_manifest(str(catalog_path))
    actual = mt.manifest_to_dict(read_back)
    assert actual == expected

    nodes = field(read_back, "nodes")
    assert list(nodes.keys()) == ["table.main.orders"]
    node = nodes["table.main.orders"]
    assert field(node, "resource_type") == "table"
    assert field(read_back, "project_name") is None