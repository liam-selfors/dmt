# hotdocs-criterion: sha256:88fdf6ad460e93e37a9eaf7948f7fb60204f3284b9ec1b61c34e909b01c19f02
import types

import model_file_loader


def make_ref():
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
        except TypeError:
            pass
    return types.SimpleNamespace(**values)


def make_doc(positions):
    ref = make_ref()
    data = {"version": 1, "entities": [{"name": "x", "columns": []}]}
    cls = getattr(model_file_loader, "RawDocument", None)
    if cls is not None:
        try:
            return cls(ref=ref, data=data, positions=positions)
        except TypeError:
            try:
                return cls(ref, data, positions)
            except TypeError:
                pass
    return types.SimpleNamespace(ref=ref, data=data, positions=positions)


def test_ac_load_006_line_of_falls_back_to_longest_ancestor():
    positions = {"": 1, "/entities": 2, "/entities/0": 3}
    doc = make_doc(positions)

    r1 = model_file_loader.line_of(doc, "/entities/0/columns/5")
    r2 = model_file_loader.line_of(doc, "/entities")
    r3 = model_file_loader.line_of(doc, "/nothing")

    assert r1 == 3
    assert r2 == 2
    assert r3 == 1
    assert (r1, r2, r3) == (3, 2, 1)