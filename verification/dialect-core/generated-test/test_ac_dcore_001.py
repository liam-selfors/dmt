# hotdocs-criterion: sha256:7d2f6bd5887a63dbd834f3af277587758b0005731332420dd3174417cd6c6ecc
import copy
import dataclasses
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
    existing = sys.modules.get("manifest_types")
    if existing is not None and hasattr(existing, "Node"):
        return existing
    here = Path(dialect_core.__file__).resolve()
    gen = next(p for p in here.parents if p.name == "gen")
    candidates = [gen]
    try:
        candidates.append(Path.cwd() / "gen")
    except Exception:
        pass
    for g in candidates:
        base = g / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        if flat.is_file():
            return load_module(str(flat), "manifest_types")
        if pkg.is_file():
            return load_module(str(pkg), "manifest_types")
    raise RuntimeError("manifest-types not found")


def _caps():
    base = dialect_core.BaseDialect().capabilities
    modes = copy.deepcopy(field(base, "modes"))
    defaults = copy.deepcopy(field(base, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    if dataclasses.is_dataclass(base):
        return dataclasses.replace(base, modes=modes, defaults=defaults)
    values = {f.name: getattr(base, f.name) for f in dataclasses.fields(dialect_core.Capabilities)}
    values["modes"] = modes
    values["defaults"] = defaults
    return dialect_core.Capabilities(**values)


def _node():
    mt = _manifest_types()
    columns = [
        mt.Column(name=n, type="bigint", nullable=False)
        for n in ["id", "a_id", "b_id", "c_id", "amount"]
    ]

    def fk(name, col, enforcement):
        return mt.ForeignKey(
            name=name,
            columns=[col],
            ref_unique_id="entity.shop.other",
            referenced_columns=["id"],
            on_delete="no_action",
            on_update="no_action",
            cardinality="many_to_one",
            optional=False,
            enforcement=enforcement,
        )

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
        unique_keys=[],
        foreign_keys=[
            fk("fk_a", "a_id", "auto"),
            fk("fk_b", "b_id", "native"),
            fk("fk_c", "c_id", "test"),
        ],
        checks=[mt.Check(name="ck_t_1", expression="amount >= 0", enforcement="auto")],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}


def test_ac_dcore_001_resolve_enforcement_modes_and_errors():
    caps = _caps()
    node = _node()

    loose = dialect_core.resolve_enforcement(node, caps, strict=False)
    assert dict(field(loose, "modes")) == EXPECTED_MODES
    loose_errors = list(field(loose, "errors"))
    assert len(loose_errors) == 1
    assert "fk_b" in loose_errors[0]
    assert "native" in loose_errors[0]

    strict = dialect_core.resolve_enforcement(node, caps, strict=True)
    assert dict(field(strict, "modes")) == EXPECTED_MODES
    strict_errors = list(field(strict, "errors"))
    assert any("fk_b" in e and "native" in e for e in strict_errors)
    assert any("fk_c" in e and "strict_constraints" in e for e in strict_errors)
    assert any("ck_t_1" in e and "strict_constraints" in e for e in strict_errors)
    assert len(strict_errors) > len(loose_errors)
    assert not any("pk_t" in e for e in strict_errors)
    assert not any("fk_a" in e for e in strict_errors)