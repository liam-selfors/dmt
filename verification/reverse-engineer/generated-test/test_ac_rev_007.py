# hotdocs-criterion: sha256:0d4636d88521a3aedde2691ea4fbef6616b3c3a45bc0af1279faeaad6c426e28
import os

import pytest

import reverse_engineer


def _real(p):
    return os.path.realpath(str(p))


def test_ac_rev_007_existing_file_refused_then_overwrite_writes_both(tmp_path):
    out_dir = tmp_path / "out"
    (out_dir / "core").mkdir(parents=True)
    existing = out_dir / "core" / "b.yml"
    existing.write_text("old", encoding="utf-8")

    files = {"core/a.yml": "x", "core/b.yml": "y"}

    # First call: overwrite defaults to False -> refused before writing anything.
    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.write_model_files(dict(files), str(out_dir))
    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert (
        "core/b.yml" in message
        or os.path.join("core", "b.yml") in message
    ), message
    assert not (out_dir / "core" / "a.yml").exists()
    assert existing.read_text(encoding="utf-8") == "old"

    # Second call: overwrite True -> both written, sorted absolute paths returned.
    result = reverse_engineer.write_model_files(dict(files), str(out_dir), overwrite=True)
    result = list(result)
    assert len(result) == 2
    result_strs = [str(p) for p in result]
    for p in result_strs:
        assert os.path.isabs(p), p
    assert result_strs == sorted(result_strs)

    expected_a = out_dir / "core" / "a.yml"
    expected_b = out_dir / "core" / "b.yml"
    assert [_real(p) for p in result_strs] == sorted([_real(expected_a), _real(expected_b)])

    assert expected_a.read_text(encoding="utf-8") == "x"
    assert expected_b.read_text(encoding="utf-8") == "y"