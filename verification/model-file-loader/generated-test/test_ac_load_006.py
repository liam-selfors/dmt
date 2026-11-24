# hotdocs-criterion: sha256:25a8c91587f180664a59b978976e54a0be11e6a75ab2c3efc26ccf6fceb76f84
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
            return cls(
                values["package"],
                values["path"],
                values["rel_path"],
                values["model_path"],
                values["rel_dir"],
            )
    return types.SimpleNamespace(**values)


def make_doc(positions):
    ref = make_ref()
    data = {"version": 1, "entities": [{"name": "orders", "columns": []}]}
    cls = getattr(model_file_loader, "RawDocument", None)
    if cls is not None:
        try:
            return cls(ref=ref, data=data, positions=positions)
        except TypeError:
            return cls(ref, data, positions)
    return types.SimpleNamespace(ref=ref, data=data, positions=positions)


def test_ac_load_006_line_of_falls_back_to_longest_present_ancestor():
    positions = {"": 1, "/entities": 2, "/entities/0": 3}
    doc = make_doc(positions)

    result_deep = model_file_loader.line_of(doc, "/entities/0/columns/5")
    result_exact = model_file_loader.line_of(doc, "/entities")
    result_root = model_file_loader.line_of(doc, "/nothing")

    assert result_deep == 3
    assert result_exact == 2
    assert result_root == 1