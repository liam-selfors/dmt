# hotdocs-criterion: sha256:8bb1fac62a8508837c8526ad8765b4396965907406eaf61e46d2df881301f075
import os
from pathlib import Path

import pytest

import reverse_engineer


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

    # Second call: overwrite True writes both and returns their sorted paths.
    result = reverse_engineer.write_model_files(dict(files), str(out_dir), overwrite=True)

    assert isinstance(result, list)
    assert len(result) == 2
    result_strs = [str(p) for p in result]
    assert result_strs == sorted(result_strs)
    for p in result_strs:
        assert os.path.isabs(p), p

    expected = sorted(
        [
            (out_dir / "core" / "a.yml").resolve(),
            (out_dir / "core" / "b.yml").resolve(),
        ]
    )
    assert [Path(p).resolve() for p in result_strs] == expected

    assert (out_dir / "core" / "a.yml").read_text(encoding="utf-8") == "x"
    assert (out_dir / "core" / "b.yml").read_text(encoding="utf-8") == "y"