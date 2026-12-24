# hotdocs-criterion: sha256:83d6d2116107756f71e12b0accfed7e388145eb3cd264a70e3e5d01e6a77f7ae
import dataclasses


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_subclasses():
    import dialect_core

    BaseDialect = dialect_core.BaseDialect
    base_caps = BaseDialect.capabilities

    class Nv(BaseDialect):
        @property
        def capabilities(self):
            return dataclasses.replace(base_caps, not_valid=True)

    class Nf(BaseDialect):
        capabilities = dataclasses.replace(base_caps, fk_actions=False)

    return BaseDialect, Nv, Nf


def test_ac_dcore_021_capabilities_override_by_property_or_class_attribute():
    BaseDialect, Nv, Nf = _make_subclasses()

    # Construction raises nothing (a read-only property would make an
    # instance assignment of self.capabilities raise AttributeError).
    nv = Nv()
    nf = Nf()

    assert field(nv.capabilities, "not_valid") is True
    assert field(nf.capabilities, "fk_actions") is False

    assert "capabilities" not in vars(nv)
    assert "capabilities" not in vars(nf)


def test_ac_dcore_021_base_capabilities_unchanged_by_subclasses():
    BaseDialect, Nv, Nf = _make_subclasses()
    Nv()
    Nf()
    base_caps = BaseDialect.capabilities
    assert field(base_caps, "not_valid") is False
    assert field(base_caps, "fk_actions") is True