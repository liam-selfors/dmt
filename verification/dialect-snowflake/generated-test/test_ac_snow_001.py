# hotdocs-criterion: sha256:6b810d178e1c715b5019a079d0188fd3d5e95f21cc300f601af3253dd2186ede
import importlib.util
import sys
from pathlib import Path

import pytest

import dialect_snowflake


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), module_name)


def _build_node(mt):
    columns = [
        mt.Column(name="id", type="bigint", nullable=False),
        mt.Column(name="a", type="string"),
        mt.Column(name="p_id", type="bigint"),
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
        columns=columns,
        primary_key=mt.KeyConstraint(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[mt.KeyConstraint(name="uq_t_a", columns=["a"], enforcement="auto")],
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


def test_ac_snow_001_auto_modes_and_variant_rejection():
    d = dialect_snowflake.dialect()

    dialect_core = _load_dep("dialect-core")
    manifest_types = _load_dep("manifest-types")

    node = _build_node(manifest_types)
    resolved = dialect_core.resolve_enforcement(node, field(d, "capabilities"))

    modes = field(resolved, "modes")
    assert modes["pk_t"] == "informational"
    assert modes["uq_t_a"] == "informational"
    assert modes["fk_t_p"] == "informational"
    assert modes["ck_t_1"] == "test"

    with pytest.raises(ValueError):
        dialect_snowflake.dialect("x")