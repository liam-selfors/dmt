# hotdocs-criterion: sha256:17ba114887bdfe1afa3bfbc81e0d464734ac35f78d2360e18d709eda6fe1d040
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_duckdb


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_duckdb.__file__).resolve().parents if p.name == "gen")


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


BASE_CAPABILITIES = {
    "dialect": "ansi",
    "modes": {"primary_key": ["native"], "unique": ["native"],
              "foreign_key": ["native"], "check": ["native"]},
    "defaults": {"primary_key": "native", "unique": "native",
                 "foreign_key": "native", "check": "native"},
    "inline": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
    "alter_add": {"primary_key": True, "unique": True, "foreign_key": True, "check": True},
    "fk_actions": True,
    "transactional_ddl": True,
    "indexes": True,
    "identity": True,
    "comments": True,
    "grants": True,
    "rename_column": True,
    "rename_table": True,
    "alter_type": True,
    "constraint_names": True,
    "drop_constraint": True,
    "index_blocks_alter": False,
    "max_identifier_length": 63,
}

DUCKDB_OVERRIDES = {
    "dialect": "duckdb",
    "modes": {"primary_key": ["native"], "unique": ["native"],
              "foreign_key": ["native"], "check": ["native"]},
    "defaults": {"primary_key": "native", "unique": "native",
                 "foreign_key": "test", "check": "native"},
    "alter_add": {"primary_key": True, "unique": True, "foreign_key": False, "check": False},
    "fk_actions": False,
    "grants": False,
    "constraint_names": False,
    "drop_constraint": False,
    "index_blocks_alter": True,
    "max_identifier_length": 255,
}


def _norm(value):
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    return value


def _build(mt):
    parent = mt.Node(
        unique_id="entity.t.p",
        resource_type="entity",
        package="t",
        name="p",
        database=None,
        schema="core",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_p", columns=["id"], enforcement="auto"),
    )
    fk = mt.ForeignKey(
        name="fk_t_p",
        columns=["p_id"],
        ref_unique_id="entity.t.p",
        referenced_columns=["id"],
        enforcement="auto",
    )
    node = mt.Node(
        unique_id="entity.t.t",
        resource_type="entity",
        package="t",
        name="t",
        database=None,
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="p_id", type="bigint"),
            mt.Column(name="amount", type="integer"),
        ],
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        foreign_keys=[fk],
        checks=[mt.Check(name="ck_t_1", expression="amount >= 0", enforcement="auto")],
    )
    manifest = mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="t",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.t.p": parent, "entity.t.t": node},
    )
    return node, fk, manifest


def test_ac_duck_001():
    d = dialect_duckdb.dialect()
    core = load_dep("dialect-core")
    mt = load_dep("manifest-types")

    assert field(d, "name") == "duckdb"
    assert field(d, "variant") is None

    caps = field(d, "capabilities")
    node, fk, manifest = _build(mt)

    result = core.resolve_enforcement(node, caps)
    modes = field(result, "modes")
    assert modes["pk_t"] == "native"
    assert modes["fk_t_p"] == "test"
    assert modes["ck_t_1"] == "native"

    d.bind(manifest)
    with pytest.raises(core.UnsupportedOperation):
        d.add_constraint(node, "foreign_key", fk, "native")
    with pytest.raises(core.UnsupportedOperation):
        d.drop_constraint(node, "foreign_key", "fk_t_p")

    expected = dict(BASE_CAPABILITIES)
    expected.update(DUCKDB_OVERRIDES)
    for name, value in expected.items():
        assert _norm(field(caps, name)) == value, name

    inline = field(caps, "inline")
    for kind in ("primary_key", "unique", "foreign_key", "check"):
        assert inline[kind] is True
    assert field(caps, "alter_add")["check"] is False
    assert field(caps, "transactional_ddl") is True
    assert field(caps, "indexes") is True
    assert field(caps, "identity") is True
    assert field(caps, "comments") is True
    assert field(caps, "rename_column") is True
    assert field(caps, "rename_table") is True
    assert field(caps, "alter_type") is True
    assert field(caps, "grants") is False
    assert field(caps, "constraint_names") is False
    assert field(caps, "drop_constraint") is False
    assert field(caps, "index_blocks_alter") is True
    assert field(caps, "max_identifier_length") == 255