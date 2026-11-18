# hotdocs-criterion: sha256:13cdd0cc5e5782029d593ad3dd7f75a571bfafaf02788bf8d30de81685eb04c2
import types

import model_file_loader


POSITIONS = {"": 1, "/entities": 2, "/entities/0": 3}


def _make_ref():
    ref_cls = getattr(model_file_loader, "ModelFileRef", None)
    values = dict(
        package="shop",
        path="/abs/proj/models/finance/ledger.yml",
        rel_path="models/finance/ledger.yml",
        model_path="models",
        rel_dir="finance",
    )
    if ref_cls is not None:
        try:
            return ref_cls(**values)
        except TypeError:
            return ref_cls(
                values["package"],
                values["path"],
                values["rel_path"],
                values["model_path"],
                values["rel_dir"],
            )
    return types.SimpleNamespace(**values)


def _make_doc():
    ref = _make_ref()
    data = {"entities": [{"name": "ledger", "columns": []}]}
    positions = dict(POSITIONS)
    doc_cls = getattr(model_file_loader, "RawDocument", None)
    if doc_cls is not None:
        try:
            return doc_cls(ref=ref, data=data, positions=positions)
        except TypeError:
            return doc_cls(ref, data, positions)
    return types.SimpleNamespace(ref=ref, data=data, positions=positions)


def test_line_of_exact_and_ancestor_fallback():
    doc = _make_doc()

    deep = model_file_loader.line_of(doc, "/entities/0/columns/5")
    exact = model_file_loader.line_of(doc, "/entities")
    missing = model_file_loader.line_of(doc, "/nothing")

    assert (deep, exact, missing) == (3, 2, 1)


def test_line_of_deep_pointer_uses_longest_ancestor():
    doc = _make_doc()
    # "/entities/0" is the longest present ancestor, not "/entities" or "".
    assert model_file_loader.line_of(doc, "/entities/0/columns/5") == 3


def test_line_of_exact_pointer_returns_its_own_line():
    doc = _make_doc()
    assert model_file_loader.line_of(doc, "/entities") == 2


def test_line_of_unrelated_pointer_falls_back_to_root():
    doc = _make_doc()
    assert model_file_loader.line_of(doc, "/nothing") == 1