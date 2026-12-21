# hotdocs-criterion: sha256:eb7c2da22903e43e8feb6a150981f743002e3f0ffa8397630b1141fe4cf2190d
"""AC-LOAD-006: line_of falls back to the longest ancestor pointer present.

Covers: R-LOAD-006
"""
import dataclasses
import types

import pytest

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
    ref_cls = getattr(model_file_loader, "ModelFileRef", None)
    if ref_cls is not None:
        return ref_cls(**values)
    return types.SimpleNamespace(**values)


def _make_doc(positions):
    ref = _make_ref()
    data = {"version": 1, "entities": [{"name": "ledger"}]}
    doc_cls = getattr(model_file_loader, "RawDocument", None)
    if doc_cls is not None:
        return doc_cls(ref=ref, data=data, positions=dict(positions))

    @dataclasses.dataclass
    class RawDocument:
        ref: object
        data: object
        positions: dict

    return RawDocument(ref=ref, data=data, positions=dict(positions))


@pytest.fixture
def doc():
    return _make_doc(POSITIONS)


def test_absent_pointer_uses_longest_ancestor_present(doc):
    # "/entities/0/columns/5" and "/entities/0/columns" are absent;
    # "/entities/0" is the longest ancestor present.
    assert model_file_loader.line_of(doc, "/entities/0/columns/5") == 3


def test_present_pointer_returns_its_own_line(doc):
    assert model_file_loader.line_of(doc, "/entities") == 2


def test_unknown_top_level_pointer_falls_back_to_root(doc):
    assert model_file_loader.line_of(doc, "/nothing") == 1


def test_results_are_3_2_and_1(doc):
    results = [
        model_file_loader.line_of(doc, pointer)
        for pointer in ("/entities/0/columns/5", "/entities", "/nothing")
    ]
    assert results == [3, 2, 1]


def test_line_of_does_not_mutate_positions(doc):
    for pointer in ("/entities/0/columns/5", "/entities", "/nothing"):
        model_file_loader.line_of(doc, pointer)
    assert doc.positions == POSITIONS