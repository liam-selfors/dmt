# hotdocs-criterion: sha256:e89b04bb1982aca54c670db9f215b0f96e5a5fd91fcb926c2ceeb7a2a3b11d7f
import importlib.util
import os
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
    gen = next(p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _node(mt):
    columns = [
        mt.Column(name="id", type="integer", nullable=False, default=None,
                  identity=False, description="", classification=None, tags=[],
                  accepted_values=None, meta={}, renamed_from=None),
        mt.Column(name="p_id", type="integer", nullable=True, default=None,
                  identity=False, description="", classification=None, tags=[],
                  accepted_values=None, meta={}, renamed_from=None),
        mt.Column(name="a", type="string", nullable=True, default=None,
                  identity=False, description="", classification=None, tags=[],
                  accepted_values=None, meta={}, renamed_from=None),
        mt.Column(name="status", type="string", nullable=True, default=None,
                  identity=False, description="", classification=None, tags=[],
                  accepted_values=["a", "b"], meta={}, renamed_from=None),
    ]
    return mt.Node(
        unique_id="entity.proj.t",
        resource_type="entity",
        package="proj",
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
        unique_keys=[mt.KeyConstraint(name="uq_t_a", columns=["a"], enforcement="auto")],
        foreign_keys=[
            mt.ForeignKey(
                name="fk_t_p",
                columns=["p_id"],
                ref_unique_id="entity.proj.p",
                referenced_columns=["id"],
                on_delete="no_action",
                on_update="no_action",
                cardinality="many_to_one",
                optional=False,
                enforcement="auto",
            )
        ],
        checks=[mt.Check(name="ck_t_1", expression="id > 0", enforcement="auto")],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def test_ac_dcore_002_resolved_constraints_exactly():
    mt = _manifest_types()
    node = _node(mt)
    caps = dialect_core.BaseDialect().capabilities

    result = dialect_core.resolve_enforcement(node, caps)

    modes = field(result, "modes")
    kinds = field(result, "kinds")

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