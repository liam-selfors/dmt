# hotdocs-criterion: sha256:0fb2b13a51b624f4479d03471c91784457d467392b0b72ce44d31174a8c3e347
import os

import pytest

import reverse_engineer


def _norm(p):
    return os.path.normcase(os.path.realpath(os.fspath(p)))


def test_ac_rev_007_write_model_files_refuses_then_overwrites(tmp_path):
    out_dir = tmp_path / "out"
    (out_dir / "core").mkdir(parents=True)
    existing = out_dir / "core" / "b.yml"
    existing.write_text("old", encoding="utf-8")

    files = {"core/a.yml": "x", "core/b.yml": "y"}

    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.write_model_files(files, str(out_dir))

    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert (
        "core/b.yml" in message
        or os.path.join("core", "b.yml") in message
    ), message

    # Nothing was written before the error.
    assert not (out_dir / "core" / "a.yml").exists()
    assert existing.read_text(encoding="utf-8") == "old"

    result = reverse_engineer.write_model_files(files, str(out_dir), overwrite=True)

    result = list(result)
    assert len(result) == 2
    result_strs = [os.fspath(p) for p in result]
    for p in result_strs:
        assert os.path.isabs(p), p
    assert result_strs == sorted(result_strs)

    expected = sorted(
        [
            _norm(out_dir / "core" / "a.yml"),
            _norm(out_dir / "core" / "b.yml"),
        ]
    )
    assert sorted(_norm(p) for p in result_strs) == expected

    assert (out_dir / "core" / "a.yml").read_text(encoding="utf-8") == "x"
    assert (out_dir / "core" / "b.yml").read_text(encoding="utf-8") == "y"