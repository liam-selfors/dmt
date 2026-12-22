# hotdocs-criterion: sha256:53f1f097acd1ecfb9f57ce8dcad9619fe1ac19d44122c9bd3cba89613d2196bf
"""AC-REV-007: write_model_files refuses to overwrite existing files unless overwrite=True.

Covers: R-REV-007
"""
import os

import pytest

import reverse_engineer


def _names_b(message):
    candidates = [
        "core/b.yml",
        os.path.join("core", "b.yml"),
    ]
    return any(c in message for c in candidates)


def test_ac_rev_007_existing_file_blocks_write_then_overwrite_writes_both(tmp_path):
    out_dir = tmp_path / "out"
    (out_dir / "core").mkdir(parents=True)
    existing = out_dir / "core" / "b.yml"
    existing.write_text("old", encoding="utf-8")

    files = {"core/a.yml": "x", "core/b.yml": "y"}

    # First call: overwrite defaults to False -> must refuse before writing anything.
    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.write_model_files(dict(files), str(out_dir))

    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert _names_b(message), "error must name core/b.yml, got: " + repr(message)

    assert not (out_dir / "core" / "a.yml").exists(), "core/a.yml must not be written"
    assert existing.read_text(encoding="utf-8") == "old", "core/b.yml must not be touched"

    # Second call: overwrite=True -> writes both and returns sorted absolute paths.
    result = reverse_engineer.write_model_files(dict(files), str(out_dir), overwrite=True)

    result = list(result)
    assert len(result) == 2
    for p in result:
        assert os.path.isabs(str(p)), "returned path must be absolute: " + repr(p)
    as_text = [str(p) for p in result]
    assert as_text == sorted(as_text), "returned paths must be sorted"

    expected = sorted(
        [
            os.path.realpath(str(out_dir / "core" / "a.yml")),
            os.path.realpath(str(out_dir / "core" / "b.yml")),
        ]
    )
    assert sorted(os.path.realpath(p) for p in as_text) == expected

    assert (out_dir / "core" / "a.yml").read_text(encoding="utf-8") == "x"
    assert (out_dir / "core" / "b.yml").read_text(encoding="utf-8") == "y"