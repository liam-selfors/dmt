# hotdocs-criterion: sha256:7829d6898b930d45853cce5e28d2089d88e69a02271869d0f81226038c605bbb
import os

import pytest

import reverse_engineer


def _norm(p):
    return os.path.normcase(os.path.realpath(str(p)))


def test_write_model_files_refuses_existing_then_overwrites(tmp_path):
    out_dir = tmp_path / "out"
    (out_dir / "core").mkdir(parents=True)
    existing = out_dir / "core" / "b.yml"
    existing.write_text("original", encoding="utf-8")

    files = {"core/a.yml": "x", "core/b.yml": "y"}

    # First call: overwrite defaults to False -> must refuse before writing anything.
    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.write_model_files(files, str(out_dir))

    assert isinstance(excinfo.value, ValueError)
    message = str(excinfo.value)
    assert ("core/b.yml" in message) or (os.path.join("core", "b.yml") in message)
    assert not (out_dir / "core" / "a.yml").exists()
    assert existing.read_text(encoding="utf-8") == "original"

    # Second call: overwrite True -> writes both and returns sorted absolute paths.
    result = reverse_engineer.write_model_files(files, str(out_dir), overwrite=True)

    result = list(result)
    assert len(result) == 2
    for p in result:
        assert os.path.isabs(str(p))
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