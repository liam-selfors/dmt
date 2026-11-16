import types

import model_file_loader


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
        except Exception:
            pass
    return types.SimpleNamespace(**values)


def _make_doc(positions):
    data = {"version": 1, "entities": [{"name": "x", "columns": []}]}
    doc_cls = getattr(model_file_loader, "RawDocument", None)
    if doc_cls is not None:
        try:
            return doc_cls(ref=_make_ref(), data=data, positions=positions)
        except Exception:
            try:
                return doc_cls(_make_ref(), data, positions)
            except Exception:
                pass
    return types.SimpleNamespace(ref=_make_ref(), data=data, positions=positions)


def test_line_of_falls_back_to_longest_present_ancestor():
    positions = {"": 1, "/entities": 2, "/entities/0": 3}
    doc = _make_doc(positions)

    deep = model_file_loader.line_of(doc, "/entities/0/columns/5")
    exact = model_file_loader.line_of(doc, "/entities")
    unknown_top = model_file_loader.line_of(doc, "/nothing")

    assert deep == 3
    assert exact == 2
    assert unknown_top == 1