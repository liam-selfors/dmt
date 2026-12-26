# hotdocs-criterion: sha256:8778a04df3d7d0123d2f208de0c3c2c48b6d2a8af03588f08012c696d1b80209
import dataclasses

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_classes():
    base_caps = dialect_core.BaseDialect.capabilities
    nv_caps = dataclasses.replace(base_caps, not_valid=True)
    nf_caps = dataclasses.replace(base_caps, fk_actions=False)

    class Nv(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return nv_caps

    class Nf(dialect_core.BaseDialect):
        capabilities = nf_caps

    return Nv, Nf


def test_ac_dcore_021_capabilities_overridable_by_property_and_class_attribute():
    Nv, Nf = _make_classes()

    # Construction raises nothing.
    nv = Nv()
    nf = Nf()

    assert field(nv.capabilities, "not_valid") is True
    assert field(nf.capabilities, "fk_actions") is False

    assert "capabilities" not in vars(nv)
    assert "capabilities" not in vars(nf)


def test_ac_dcore_021_base_capabilities_is_class_attribute_not_shadowed():
    base = dialect_core.BaseDialect()
    assert "capabilities" not in vars(base)
    assert field(base.capabilities, "not_valid") is False
    assert field(base.capabilities, "fk_actions") is True