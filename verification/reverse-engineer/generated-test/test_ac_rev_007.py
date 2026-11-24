# hotdocs-criterion: sha256:1d0a54bc73e8378eed4af05268e78c405948e50a1829f55c86c03597c7b7efb6
import os

import pytest

import reverse_engineer


def _norm(p):
    return os.path.normcase(os.path.realpath(os.path.abspath(str(p))))


def test_write_model_files_refuses_existing_then_overwrites(tmp_path):
    out_dir = tmp_path / "out"
    (out_dir / "core").mkdir(parents=True)
    existing = out_dir / "core" / "b.yml"
    existing.write_text("old", encoding="utf-8")

    files = {"core/a.yml": "x", "core/b.yml": "y"}

    with pytest.raises(reverse_engineer.ReverseEngineerError) as excinfo:
        reverse_engineer.write_model_files(files, str(out_dir))

    message = str(excinfo.value)
    assert ("core/b.yml" in message) or (os.path.join("core", "b.yml") in message)
    assert not (out_dir / "core" / "a.yml").exists()
    assert existing.read_text(encoding="utf-8") == "old"

    result = reverse_engineer.write_model_files(files, str(out_dir), overwrite=True)

    expected = sorted(
        [
            str((out_dir / "core" / "a.yml").resolve()),
            str((out_dir / "core" / "b.yml").resolve()),
        ]
    )
    result_list = list(result)
    assert len(result_list) == 2
    for p in result_list:
        assert os.path.isabs(str(p))
    assert [str(p) for p in result_list] == sorted(str(p) for p in result_list)
    assert sorted(_norm(p) for p in result_list) == sorted(_norm(p) for p in expected)

    assert (out_dir / "core" / "a.yml").read_text(encoding="utf-8") == "x"
    assert (out_dir / "core" / "b.yml").read_text(encoding="utf-8") == "y"