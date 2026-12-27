# hotdocs-criterion: sha256:fc18b449b4e661886dff5b5484d161bc0cdb1054029c3e5cbfc3c5d3a6a723ac
"""AC-DCORE-031: BaseDialect.stored_name (R-DCORE-021)."""

import dialect_core


def make_pg_class():
    base = dialect_core.BaseDialect

    def fold_identifier(self, name):
        return name.lower()

    return type("Pg", (base,), {"fold_identifier": fold_identifier})


def test_ac_dcore_031_stored_name():
    Pg = make_pg_class()
    d = dialect_core.BaseDialect()
    p = Pg()
    q = p.with_stored_names({"Sales"})

    # Base dialect: fold is identity, so the name is unchanged.
    assert d.stored_name("Sales") == "Sales"

    # Quoting off, plain identifiers fold.
    assert p.stored_name("Sales") == "sales"
    assert p.stored_name("sales") == "sales"

    # A name that needs quotes is rendered quoted, so it is stored as written.
    assert p.stored_name("My Sales") == "My Sales"

    # A reserved word is rendered quoted, so it is stored as written.
    assert p.stored_name("select") == "select"

    # A stored name of with_stored_names is rendered quoted: unchanged.
    assert q.stored_name("Sales") == "Sales"
    # Other names on the copy still fold.
    assert q.stored_name("Other") == "other"

    # With quoting on, every name is rendered quoted: unchanged.
    pq = Pg(quoting=True)
    assert pq.stored_name("Sales") == "Sales"


def test_ac_dcore_031_consistent_with_quote_identifier():
    Pg = make_pg_class()
    p = Pg()
    q = p.with_stored_names({"Sales"})
    pq = Pg(quoting=True)
    for dialect in (dialect_core.BaseDialect(), p, q, pq):
        for name in ("Sales", "sales", "My Sales", "select", "Other"):
            if dialect.quote_identifier(name) != name:
                expected = name
            else:
                expected = dialect.fold_identifier(name)
            assert dialect.stored_name(name) == expected