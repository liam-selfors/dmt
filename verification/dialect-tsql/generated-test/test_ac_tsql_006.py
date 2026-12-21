# hotdocs-criterion: sha256:208fcf545f35187e9b7d86ca942103a385b4edcfc6ba3cdba43cfaca43d43f97
import importlib.util
import sys
from pathlib import Path

import dialect_tsql


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(dialect_tsql.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _node():
    mt = _load_dependency("manifest-types")
    column = mt.Column(name="id", type="bigint")
    return mt.Node(
        unique_id="entity.p.t",
        resource_type="entity",
        package="p",
        name="t",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[column],
        physical={"synapse": {"distribution": "hash", "distribution_column": "id"}},
        original_file_path="models/t.yml",
    )


def test_ac_tsql_006_synapse_create_table_with_clause():
    d = dialect_tsql.dialect("synapse")
    statements = d.create_table(_node(), {})
    assert isinstance(statements, list)
    creates = [s for s in statements if s.startswith("CREATE TABLE")]
    assert len(creates) == 1, statements
    assert creates[0].endswith(") WITH (DISTRIBUTION = HASH(id), CLUSTERED COLUMNSTORE INDEX)"), creates[0]


def test_ac_tsql_006_synapse_validate_physical_messages():
    d = dialect_tsql.dialect("synapse")

    m1 = list(d.validate_physical({"distribution": "hash"}))
    assert m1, m1
    assert "distribution_column is required for hash distribution" in m1, m1

    m2 = list(d.validate_physical({"index": "bitmap"}))
    assert m2, m2
    assert any(str(m).startswith("index must be ") for m in m2), m2
    assert not any("unknown physical option" in str(m) for m in m2), m2

    m3 = list(d.validate_physical({"data_compression": "page"}))
    assert "unknown physical option data_compression" in m3, m3