# hotdocs-criterion: sha256:bb861d17e859473e6aecc5c9d73ff8b6f945bb38df8c17756b58b3b0543f67f0
import os

import pytest

import reverse_engineer


def _norm(p):
    return os.path.normcase(os.path.realpath(str(p)))


def test_ac_rev_007_existing_file_refused_then_overwritten(tmp_path):
    out_dir = tmp_path / "out"
    (out_dir / "core").mkdir(parents=True)
    existing = out_dir / "core" / "b.yml"
    existing.write_text("old", encoding="utf-8")

    files = {"core/a.yml": "x", "core/b.yml": "y"}

    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.write_model_files(dict(files), str(out_dir))

    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert (
        "core/b.yml" in message
        or os.path.join("core", "b.yml") in message
    ), message

    # Nothing was written before the refusal.
    assert not (out_dir / "core" / "a.yml").exists()
    assert existing.read_text(encoding="utf-8") == "old"

    result = reverse_engineer.write_model_files(
        dict(files), str(out_dir), overwrite=True
    )

    assert (out_dir / "core" / "a.yml").read_text(encoding="utf-8") == "x"
    assert (out_dir / "core" / "b.yml").read_text(encoding="utf-8") == "y"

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
    assert [_norm(p) for p in result] == expected