# hotdocs-criterion: sha256:07f7f695f5f3f7e146647fac1751fc9020ce59d6a2795c1cab8c2297444c2d67
import dataclasses

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_classes():
    base_caps = dialect_core.BaseDialect.capabilities

    class Nv(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return dataclasses.replace(
                dialect_core.BaseDialect.capabilities, not_valid=True
            )

    class Nf(dialect_core.BaseDialect):
        capabilities = dataclasses.replace(base_caps, fk_actions=False)

    return Nv, Nf


def test_ac_dcore_021_capabilities_overridable_by_property_or_class_attribute():
    Nv, Nf = _make_classes()

    # Construction raises nothing.
    nv = Nv()
    nf = Nf()

    # The property's value is what the instance sees.
    assert field(nv.capabilities, "not_valid") is True
    assert field(Nv().capabilities, "not_valid") is True

    # The subclass's class attribute is what the instance sees.
    assert field(nf.capabilities, "fk_actions") is False
    assert field(Nf().capabilities, "fk_actions") is False

    # BaseDialect.__init__ does not shadow capabilities on the instance.
    assert "capabilities" not in vars(nv)
    assert "capabilities" not in vars(nf)
    assert "capabilities" not in vars(Nv())
    assert "capabilities" not in vars(Nf())


def test_ac_dcore_021_base_class_attribute_unchanged():
    Nv, Nf = _make_classes()
    Nv()
    Nf()
    base_caps = dialect_core.BaseDialect.capabilities
    assert field(base_caps, "not_valid") is False
    assert field(base_caps, "fk_actions") is True