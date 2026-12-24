# hotdocs-criterion: sha256:2927245478049cfaab454b68ac0c4f33a3cc5f3c69a760864f6aa64cba3ab09b
import copy
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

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
    gens = [p for p in Path(dialect_core.__file__).resolve().parents if p.name == "gen"]
    for gen in gens:
        base = gen / "manifest-types"
        flat = base / "manifest_types.py"
        pkg = base / "manifest_types" / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        existing = sys.modules.get("manifest_types")
        if existing is not None:
            f = getattr(existing, "__file__", None)
            if f and Path(f).resolve() == path.resolve():
                return existing
        return load_module(str(path), "manifest_types")
    return None


def _build_node():
    mt = _manifest_types()
    if mt is not None and all(
        hasattr(mt, n) for n in ("Node", "KeyConstraint", "ForeignKey", "Check")
    ):
        KC, FK, CK, Node = mt.KeyConstraint, mt.ForeignKey, mt.Check, mt.Node
    else:
        def KC(**kw):
            return SimpleNamespace(**kw)

        def FK(**kw):
            base = dict(on_delete="no_action", on_update="no_action",
                        cardinality="many_to_one", optional=False)
            base.update(kw)
            return SimpleNamespace(**base)

        def CK(**kw):
            return SimpleNamespace(**kw)

        def Node(**kw):
            return SimpleNamespace(**kw)

    def fk(name, enforcement):
        return FK(
            name=name,
            columns=["a_id"],
            ref_unique_id="entity.shop.a",
            referenced_columns=["id"],
            on_delete="no_action",
            on_update="no_action",
            cardinality="many_to_one",
            optional=False,
            enforcement=enforcement,
        )

    return Node(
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
        columns=[],
        primary_key=KC(name="pk_t", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[fk("fk_a", "auto"), fk("fk_b", "native"), fk("fk_c", "test")],
        checks=[CK(name="ck_t_1", expression="id >= 0", enforcement="auto")],
        indexes=[],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path="models/t.yml",
    )


def _build_caps():
    caps = copy.deepcopy(dialect_core.BaseDialect().capabilities)
    modes = dict(field(caps, "modes"))
    defaults = dict(field(caps, "defaults"))
    modes["foreign_key"] = ["informational"]
    defaults["foreign_key"] = "informational"
    modes["check"] = []
    defaults["check"] = "test"
    if isinstance(caps, dict):
        caps["modes"] = modes
        caps["defaults"] = defaults
    else:
        caps.modes = modes
        caps.defaults = defaults
    return caps


EXPECTED_MODES = {
    "pk_t": "native",
    "fk_a": "informational",
    "fk_b": "test",
    "fk_c": "test",
    "ck_t_1": "test",
}


def test_resolve_enforcement_non_strict_and_strict():
    node = _build_node()
    caps = _build_caps()
    dialect_name = field(caps, "dialect")

    loose = dialect_core.resolve_enforcement(node, caps, strict=False)
    strict = dialect_core.resolve_enforcement(node, caps, strict=True)

    for result in (loose, strict):
        modes = dict(field(result, "modes"))
        assert modes == EXPECTED_MODES

    loose_errors = list(field(loose, "errors"))
    assert len(loose_errors) == 1, loose_errors
    msg = loose_errors[0]
    assert "fk_b" in msg
    assert "native" in msg
    assert "strict_constraints" not in msg
    assert dialect_name in msg

    strict_errors = list(field(strict, "errors"))
    # The non-strict error is still present.
    assert any("fk_b" in e and "native" in e and "strict_constraints" not in e
               for e in strict_errors), strict_errors
    # Additional strict errors for constraints resolving to test.
    assert any("fk_c" in e and "strict_constraints" in e for e in strict_errors), strict_errors
    assert any("ck_t_1" in e and "strict_constraints" in e for e in strict_errors), strict_errors
    assert len(strict_errors) > len(loose_errors)
    # Constraints not resolving to test get no strict error.
    for name in ("pk_t", "fk_a"):
        assert not any(name in e and "strict_constraints" in e for e in strict_errors), strict_errors