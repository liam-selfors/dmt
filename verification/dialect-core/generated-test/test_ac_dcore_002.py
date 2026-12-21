# hotdocs-criterion: sha256:36f58ca863bfc4f77ec289a6c5192ca25a8e18da506d8adca120be13105f990a
"""AC-DCORE-002: resolve_enforcement resolves exactly the node's constraints.

Covers: R-DCORE-002
"""
import importlib.util
import sys
from pathlib import Path

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(
        p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "manifest-types"
    if (base / "manifest_types.py").is_file():
        path = base / "manifest_types.py"
    else:
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None:
        try:
            if Path(existing_file).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def _build_node(mt):
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a", type="string", nullable=False),
        mt.Column(name="p_id", type="bigint", nullable=True),
        mt.Column(
            name="status", type="string", nullable=False, accepted_values=["a", "b"]
        ),
    ]
    return mt.Node(
        unique_id="entity.shop.t",
        resource_type="entity",
        package="shop",
        name="t",
        schema="core",
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"]),
        unique_keys=[mt.KeyConstraint(name="uq_t_a", columns=["a"])],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_t_p",
                columns=["p_id"],
                ref_unique_id="entity.shop.p",
                referenced_columns=["id"],
            )
        ],
        checks=[mt.Check(name="ck_t_1", expression="id > 0")],
        original_file_path="models/t.yml",
    )


def test_ac_dcore_002_resolved_constraints_are_exactly_the_nodes():
    mt = _manifest_types()
    node = _build_node(mt)
    capabilities = dialect_core.BaseDialect().capabilities

    resolved = dialect_core.resolve_enforcement(node, capabilities)

    modes = dict(field(resolved, "modes"))
    kinds = dict(field(resolved, "kinds"))

    expected_kinds = {
        "pk_t": "primary_key",
        "uq_t_a": "unique",
        "fk_t_p": "foreign_key",
        "ck_t_1": "check",
        "ck_t_status_values": "check",
    }

    assert len(modes) == 5
    assert set(modes) == set(expected_kinds)
    assert kinds == expected_kinds