# hotdocs-criterion: sha256:a4c97af4c887b2f36591d7ef43da8f4c75c498a38ed32361e267dc31a9d8725f
import dataclasses

import dialect_core


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_classes():
    base_caps = dialect_core.BaseDialect.capabilities

    class Nv(dialect_core.BaseDialect):
        @property
        def capabilities(self):
            return dataclasses.replace(dialect_core.BaseDialect.capabilities, not_valid=True)

    class Nf(dialect_core.BaseDialect):
        capabilities = dataclasses.replace(base_caps, fk_actions=False)

    return Nv, Nf


def test_ac_dcore_021_capabilities_overridable_by_property_and_class_attribute():
    base_caps = dialect_core.BaseDialect.capabilities
    assert isinstance(base_caps, dialect_core.Capabilities)

    Nv, Nf = _make_classes()

    # Construction raises nothing (a read-only property would make an
    # instance assignment of self.capabilities raise AttributeError).
    nv = Nv()
    nf = Nf()

    assert field(nv.capabilities, "not_valid") is True
    assert field(nf.capabilities, "fk_actions") is False

    assert "capabilities" not in vars(nv)
    assert "capabilities" not in vars(nf)


def test_ac_dcore_021_with_quoting_keyword():
    Nv, Nf = _make_classes()

    nv = Nv(quoting=True)
    nf = Nf(quoting=True)

    assert field(nv.capabilities, "not_valid") is True
    assert field(nf.capabilities, "fk_actions") is False
    assert "capabilities" not in vars(nv)
    assert "capabilities" not in vars(nf)


def test_ac_dcore_021_base_unchanged():
    Nv, Nf = _make_classes()
    Nv()
    Nf()
    base_caps = dialect_core.BaseDialect.capabilities
    assert field(base_caps, "not_valid") is False
    assert field(base_caps, "fk_actions") is True
    base = dialect_core.BaseDialect()
    assert "capabilities" not in vars(base)