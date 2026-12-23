# hotdocs-criterion: sha256:62ed63b84a285809eaaf858c6db1440b7f9d85c0c2d1fb34375471994ca5f5f0
import os

import pytest

import reverse_engineer


def _norm(p):
    return os.path.normcase(os.path.realpath(str(p)))


def test_ac_rev_007_refuses_existing_then_overwrites(tmp_path):
    out_dir = tmp_path / "out"
    (out_dir / "core").mkdir(parents=True)
    existing = out_dir / "core" / "b.yml"
    existing.write_text("old", encoding="utf-8")

    files = {"core/a.yml": "x", "core/b.yml": "y"}

    # First call: overwrite defaults to False, so it must refuse before writing anything.
    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.write_model_files(files, str(out_dir))

    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert (
        "core/b.yml" in message
        or os.path.join("core", "b.yml") in message
        or str(existing) in message
    ), message
    assert "core/a.yml" not in message and os.path.join("core", "a.yml") not in message
    assert not (out_dir / "core" / "a.yml").exists()
    assert existing.read_text(encoding="utf-8") == "old"

    # Second call: overwrite True writes both and returns their sorted absolute paths.
    result = reverse_engineer.write_model_files(files, str(out_dir), overwrite=True)

    result = list(result)
    assert len(result) == 2
    for p in result:
        assert os.path.isabs(str(p)), p
    assert [str(p) for p in result] == sorted(str(p) for p in result)

    expected = sorted(
        [
            _norm(out_dir / "core" / "a.yml"),
            _norm(out_dir / "core" / "b.yml"),
        ]
    )
    assert sorted(_norm(p) for p in result) == expected

    assert (out_dir / "core" / "a.yml").read_text(encoding="utf-8") == "x"
    assert (out_dir / "core" / "b.yml").read_text(encoding="utf-8") == "y"