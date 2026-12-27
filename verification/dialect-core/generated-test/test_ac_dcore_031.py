# hotdocs-criterion: sha256:38a1e636c46b8149f78c9083fa6cf5772e00665c300f4d62345b8b037ad20f73
"""AC-DCORE-031: BaseDialect.stored_name (R-DCORE-021, D19)."""


def _make_pg(dialect_core):
    class Pg(dialect_core.BaseDialect):
        def fold_identifier(self, name):
            return name.lower()

    return Pg


def test_ac_dcore_031_stored_name():
    import dialect_core

    Pg = _make_pg(dialect_core)

    d = dialect_core.BaseDialect()
    p = Pg()
    q = p.with_stored_names({"Sales"})

    # Base dialect folds nothing: an unquoted name is stored unchanged.
    assert d.stored_name("Sales") == "Sales"

    # Quoting off, plain identifier: rendered unquoted, so folded.
    assert p.stored_name("Sales") == "sales"
    assert p.stored_name("sales") == "sales"

    # Needs quotes (space): rendered quoted, so unchanged.
    assert p.stored_name("My Sales") == "My Sales"

    # Reserved word: rendered quoted, so unchanged.
    assert p.stored_name("select") == "select"

    # A stored name of with_stored_names is rendered quoted, so unchanged.
    assert q.stored_name("Sales") == "Sales"
    # Other names are still folded.
    assert q.stored_name("Other") == "other"

    # Quoting on: every name is rendered quoted, so unchanged.
    assert Pg(quoting=True).stored_name("Sales") == "Sales"