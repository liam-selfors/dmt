# hotdocs-criterion: sha256:a9037d32253dc7e7b409130ae78b92f6199ed9e4dcf222669a6ff51c7bed3ebf
import copy
import dataclasses


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _with(caps, **changes):
    try:
        return dataclasses.replace(caps, **changes)
    except Exception:
        new = copy.copy(caps)
        for key, val in changes.items():
            if isinstance(new, dict):
                new[key] = val
            else:
                object.__setattr__(new, key, val)
        return new


def _base_capabilities(BaseDialect):
    caps = BaseDialect.__dict__.get("capabilities", None)
    if caps is None:
        caps = getattr(BaseDialect, "capabilities", None)
    if isinstance(caps, property) or caps is None or not (
        dataclasses.is_dataclass(caps) or isinstance(caps, dict)
    ):
        caps = BaseDialect().capabilities
    return caps


def test_ac_dcore_021_capabilities_overridable_by_property_or_class_attribute():
    import dialect_core

    BaseDialect = dialect_core.BaseDialect
    base_caps = _base_capabilities(BaseDialect)

    nv_caps = _with(base_caps, not_valid=True)
    nf_caps = _with(base_caps, fk_actions=False)

    class Nv(BaseDialect):
        @property
        def capabilities(self):
            return nv_caps

    class Nf(BaseDialect):
        capabilities = nf_caps

    # Construction raises nothing (a read-only property would make an
    # assignment of self.capabilities in __init__ raise AttributeError).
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