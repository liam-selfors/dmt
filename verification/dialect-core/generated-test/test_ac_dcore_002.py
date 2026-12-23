# hotdocs-criterion: sha256:2250099f8f74b50085ffbd6489db1a648f9eacd031ee33315f01d94300044d3d
"""AC-DCORE-002: resolve_enforcement resolves exactly the node's constraints.

Covers R-DCORE-002.
"""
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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _manifest_types():
    path, module_name = _dependency_path("manifest-types")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(
            str(path)
        ):
            return existing
    return load_module(str(path), module_name)


def _build_node(mt):
    columns = [
        mt.Column(name="id", type="bigint", nullable=False, default=None,
                  identity=False, description="", classification=None,
                  tags=[], accepted_values=None, meta={}, renamed_from=None),
        mt.Column(name="a", type="string", nullable=True, default=None,
                  identity=False, description="", classification=None,
                  tags=[], accepted_values=None, meta={}, renamed_from=None),
        mt.Column(name="p_id", type="bigint", nullable=True, default=None,
                  identity=False, description="", classification=None,
                  tags=[], accepted_values=None, meta={}, renamed_from=None),
        mt.Column(name="status", type="string", nullable=True, default=None,
                  identity=False, description="", classification=None,
                  tags=[], accepted_values=["a", "b"], meta={},
                  renamed_from=None),
    ]
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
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
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"],
                                     enforcement="auto"),
        unique_keys=[mt.KeyConstraint(name="uq_t_a", columns=["a"],
                                      enforcement="auto")],
        foreign_keys=[mt.ForeignKey(
            name="fk_t_p",
            columns=["p_id"],
            ref_unique_id="entity.shop.p",
            referenced_columns=["id"],
            on_delete="no_action",
            on_update="no_action",
            cardinality="many_to_one",
            optional=False,
            enforcement="auto",
        )],
        checks=[mt.Check(name="ck_t_1", expression="id > 0",
                         enforcement="auto")],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def test_ac_dcore_002_resolved_constraints_are_exactly_the_nodes():
    mt = _manifest_types()
    node = _build_node(mt)
    caps = dialect_core.BaseDialect().capabilities

    resolved = dialect_core.resolve_enforcement(node, caps)

    modes = field(resolved, "modes")
    kinds = field(resolved, "kinds")

    expected_kinds = {
        "pk_t": "primary_key",
        "uq_t_a": "unique",
        "fk_t_p": "foreign_key",
        "ck_t_1": "check",
        "ck_t_status_values": "check",
    }

    assert set(modes.keys()) == set(expected_kinds.keys())
    assert dict(kinds) == expected_kinds