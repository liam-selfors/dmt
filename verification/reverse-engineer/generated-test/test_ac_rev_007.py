# hotdocs-criterion: sha256:53f1f097acd1ecfb9f57ce8dcad9619fe1ac19d44122c9bd3cba89613d2196bf
import os
from pathlib import Path

import pytest

import reverse_engineer


def _norm(p):
    return str(Path(p).resolve())


def test_write_model_files_refuses_existing_then_overwrites(tmp_path):
    out_dir = tmp_path / "out"
    (out_dir / "core").mkdir(parents=True)
    existing = out_dir / "core" / "b.yml"
    existing.write_text("old", encoding="utf-8")

    files = {"core/a.yml": "x", "core/b.yml": "y"}

    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.write_model_files(dict(files), str(out_dir))

    message = str(excinfo.value)
    assert ("core/b.yml" in message) or (os.path.join("core", "b.yml") in message)
    assert not (out_dir / "core" / "a.yml").exists()
    assert existing.read_text(encoding="utf-8") == "old"

    result = reverse_engineer.write_model_files(dict(files), str(out_dir), overwrite=True)

    expected = sorted(
        [
            _norm(out_dir / "core" / "a.yml"),
            _norm(out_dir / "core" / "b.yml"),
        ]
    )
    result_list = list(result)
    assert len(result_list) == 2
    for p in result_list:
        assert os.path.isabs(str(p))
    assert [str(p) for p in result_list] == sorted(str(p) for p in result_list)
    assert sorted(_norm(p) for p in result_list) == expected

    assert (out_dir / "core" / "a.yml").read_text(encoding="utf-8") == "x"
    assert (out_dir / "core" / "b.yml").read_text(encoding="utf-8") == "y"