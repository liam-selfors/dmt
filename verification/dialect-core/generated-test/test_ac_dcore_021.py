# hotdocs-criterion: sha256:ef874d82330161a1682e9e9e7c2962a2cade608e15e8dd36e5107cb6e3f956d2
import dataclasses

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_subclasses():
    base_caps = dialect_core.BaseDialect.capabilities

    class Nv(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return dataclasses.replace(base_caps, not_valid=True)

    class Nf(dialect_core.BaseDialect):
        capabilities = dataclasses.replace(base_caps, fk_actions=False)

    return Nv, Nf


def test_ac_dcore_021_capabilities_overridable_by_property_or_class_attribute():
    Nv, Nf = _make_subclasses()

    # Construction raises nothing
    nv = Nv()
    nf = Nf()

    # The property's value is what the instance sees
    assert field(nv.capabilities, "not_valid") is True
    # The subclass class attribute is what the instance sees
    assert field(nf.capabilities, "fk_actions") is False

    # BaseDialect.__init__ does not shadow capabilities on the instance
    assert "capabilities" not in vars(nv)
    assert "capabilities" not in vars(nf)

    # Fresh instances behave the same way
    assert field(Nv().capabilities, "not_valid") is True
    assert field(Nf().capabilities, "fk_actions") is False
    assert "capabilities" not in vars(Nv())
    assert "capabilities" not in vars(Nf())