# hotdocs-criterion: sha256:a1c4c9b45419309fe06550011b1ebc82848cd3d94380afdfd932d3eeb983cbf0
import os

import pytest

import reverse_engineer


def _real(p):
    return os.path.realpath(str(p))


def test_ac_rev_007_existing_file_refused_then_overwritten(tmp_path):
    out_dir = tmp_path / "out"
    (out_dir / "core").mkdir(parents=True)
    existing = out_dir / "core" / "b.yml"
    existing.write_text("old", encoding="utf-8")

    files = {"core/a.yml": "x", "core/b.yml": "y"}

    # First call: overwrite defaults to False; must refuse before writing anything.
    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.write_model_files(dict(files), str(out_dir))

    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert (
        "core/b.yml" in message
        or os.path.join("core", "b.yml") in message
        or "core\\b.yml" in message
    ), message

    assert not (out_dir / "core" / "a.yml").exists()
    assert existing.read_text(encoding="utf-8") == "old"

    # Second call: overwrite True writes both and returns their sorted absolute paths.
    result = reverse_engineer.write_model_files(dict(files), str(out_dir), overwrite=True)

    result = list(result)
    assert len(result) == 2
    for p in result:
        assert os.path.isabs(str(p)), p
    assert [str(p) for p in result] == sorted(str(p) for p in result)

    expected = [
        _real(out_dir / "core" / "a.yml"),
        _real(out_dir / "core" / "b.yml"),
    ]
    assert [_real(p) for p in result] == expected

    assert (out_dir / "core" / "a.yml").read_text(encoding="utf-8") == "x"
    assert (out_dir / "core" / "b.yml").read_text(encoding="utf-8") == "y"