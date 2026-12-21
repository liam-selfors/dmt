# hotdocs-criterion: sha256:a8111a55c8a7c6171f1eb949a5ad8f52568ec5f32025b9b9cdec704c49907a39
"""AC-DCORE-002: resolve_enforcement resolves exactly the node's constraints.

Given a node with primary key pk_t, unique key uq_t_a, foreign key fk_t_p,
check ck_t_1 and column status with accepted_values ["a", "b"]
When resolve_enforcement is called with the base Capabilities
Then modes has exactly pk_t, uq_t_a, fk_t_p, ck_t_1 and ck_t_status_values,
and kinds maps them to primary_key, unique, foreign_key, check, check.
"""

import importlib.util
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


def _manifest_types():
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node"):
        return existing
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(path, "manifest_types")


def _build_node(mt):
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a", type="string"),
        mt.Column(name="p_id", type="bigint"),
        mt.Column(name="status", type="string", accepted_values=["a", "b"]),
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
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[
            mt.KeyConstraint(name="uq_t_a", columns=["a"], enforcement="auto")
        ],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_t_p",
                columns=["p_id"],
                ref_unique_id="entity.shop.p",
                referenced_columns=["id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
        checks=[mt.Check(name="ck_t_1", expression="id >= 0", enforcement="auto")],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def test_resolve_enforcement_resolves_exactly_the_node_constraints():
    mt = _manifest_types()
    node = _build_node(mt)
    caps = dialect_core.BaseDialect().capabilities

    resolved = dialect_core.resolve_enforcement(node, caps)

    modes = field(resolved, "modes")
    kinds = field(resolved, "kinds")

    expected_names = {"pk_t", "uq_t_a", "fk_t_p", "ck_t_1", "ck_t_status_values"}
    assert set(modes.keys()) == expected_names
    assert len(modes) == 5

    assert dict(kinds) == {
        "pk_t": "primary_key",
        "uq_t_a": "unique",
        "fk_t_p": "foreign_key",
        "ck_t_1": "check",
        "ck_t_status_values": "check",
    }