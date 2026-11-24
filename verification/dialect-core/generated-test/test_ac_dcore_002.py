# hotdocs-criterion: sha256:f483479cef08cb45c551f492e4bfe7e8f104aac881dd5c3425130f73f222c846
import importlib.util
import os
import sys
from pathlib import Path

import dialect_core


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _build_node(mt):
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a", type="string"),
        mt.Column(name="p_id", type="bigint"),
        mt.Column(name="status", type="string", accepted_values=["a", "b"]),
    ]
    return mt.Node(
        unique_id="entity.pkg.t",
        resource_type="entity",
        package="pkg",
        name="t",
        database=None,
        schema="core",
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[mt.KeyConstraint(name="uq_t_a", columns=["a"], enforcement="auto")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_t_p",
                columns=["p_id"],
                ref_unique_id="entity.pkg.p",
                referenced_columns=["id"],
                enforcement="auto",
            )
        ],
        checks=[mt.Check(name="ck_t_1", expression="id > 0", enforcement="auto")],
        original_file_path="models/t.yml",
    )


def test_ac_dcore_002_resolved_constraints_are_exactly_the_nodes():
    mt = _load_dependency("manifest-types")
    node = _build_node(mt)
    caps = dialect_core.BaseDialect().capabilities

    result = dialect_core.resolve_enforcement(node, caps)

    modes = field(result, "modes")
    kinds = field(result, "kinds")

    expected = {"pk_t", "uq_t_a", "fk_t_p", "ck_t_1", "ck_t_status_values"}
    assert set(modes.keys()) == expected
    assert len(modes) == 5
    assert dict(kinds) == {
        "pk_t": "primary_key",
        "uq_t_a": "unique",
        "fk_t_p": "foreign_key",
        "ck_t_1": "check",
        "ck_t_status_values": "check",
    }