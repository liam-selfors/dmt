# hotdocs-criterion: sha256:9145bb3ff508c294d282db03a2a9e0d44377c751364c97ad9c21d4f7274ac948
import types

import model_file_loader


POSITIONS = {"": 1, "/entities": 2, "/entities/0": 3}


def _make_ref():
    values = {
        "package": "shop",
        "path": "/abs/proj/models/finance/ledger.yml",
        "rel_path": "models/finance/ledger.yml",
        "model_path": "models",
        "rel_dir": "finance",
    }
    cls = getattr(model_file_loader, "ModelFileRef", None)
    if cls is not None:
        try:
            return cls(**values)
        except Exception:
            pass
    return types.SimpleNamespace(**values)


def _make_doc():
    ref = _make_ref()
    data = {"version": 1, "entities": [{"name": "ledger", "columns": []}]}
    positions = dict(POSITIONS)
    cls = getattr(model_file_loader, "RawDocument", None)
    if cls is not None:
        try:
            return cls(ref=ref, data=data, positions=positions, scalar_texts={})
        except Exception:
            try:
                return cls(ref, data, positions, {})
            except Exception:
                pass
    return types.SimpleNamespace(
        ref=ref, data=data, positions=positions, scalar_texts={}
    )


def test_ac_load_006_line_of_falls_back_to_longest_present_ancestor():
    doc = _make_doc()

    deep = model_file_loader.line_of(doc, "/entities/0/columns/5")
    exact = model_file_loader.line_of(doc, "/entities")
    missing = model_file_loader.line_of(doc, "/nothing")

    assert deep == 3
    assert exact == 2
    assert missing == 1
    assert (deep, exact, missing) == (3, 2, 1)