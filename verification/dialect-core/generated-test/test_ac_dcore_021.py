# hotdocs-criterion: sha256:da1091b73a959e4076e989ae47b04bbbc787acba28a7d70daa5d7d7cc7122acc
import dataclasses
import importlib


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_classes():
    dialect_core = importlib.import_module("dialect_core")
    base = dialect_core.BaseDialect
    base_caps = base.__dict__.get("capabilities", None)
    if base_caps is None:
        base_caps = getattr(base, "capabilities")
    assert dataclasses.is_dataclass(base_caps) and not isinstance(base_caps, type), (
        "BaseDialect.capabilities must be a Capabilities class attribute, got "
        + repr(base_caps)
    )

    nv_caps = dataclasses.replace(base_caps, not_valid=True)

    class Nv(base):
        @property
        def capabilities(self):
            return nv_caps

    class Nf(base):
        capabilities = dataclasses.replace(base_caps, fk_actions=False)

    return Nv, Nf


def test_ac_dcore_021_capabilities_overridable_by_property_or_class_attribute():
    Nv, Nf = _make_classes()

    # Construction raises nothing.
    nv = Nv()
    nf = Nf()

    assert field(nv.capabilities, "not_valid") is True
    assert field(nf.capabilities, "fk_actions") is False

    assert "capabilities" not in vars(nv)
    assert "capabilities" not in vars(nf)

    assert field(Nv().capabilities, "not_valid") is True
    assert field(Nf().capabilities, "fk_actions") is False
    assert "capabilities" not in vars(Nv())
    assert "capabilities" not in vars(Nf())


def test_ac_dcore_021_construction_with_quoting_keyword():
    Nv, Nf = _make_classes()

    nv = Nv(quoting=True)
    nf = Nf(quoting=True)
    assert field(nv.capabilities, "not_valid") is True
    assert field(nf.capabilities, "fk_actions") is False
    assert "capabilities" not in vars(nv)
    assert "capabilities" not in vars(nf)