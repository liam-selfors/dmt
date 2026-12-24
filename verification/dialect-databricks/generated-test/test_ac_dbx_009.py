# hotdocs-criterion: sha256:fc81b85ec8cc727fe42ec2edb709e168bdc0f8547d4723ad9c20c7509d4edb1e
import os
import shutil
import sys
from pathlib import Path

import pytest

import dialect_databricks


_MISSING = object()


def _real_gen():
    return next(
        p for p in Path(dialect_databricks.__file__).resolve().parents if p.name == "gen"
    )


def _real_core_file(real):
    base = real / "dialect-core"
    flat = base / "dialect_core.py"
    if flat.is_file():
        return flat
    return base / "dialect_core" / "__init__.py"


def _build_root(root, package_shape):
    real = _real_gen()
    gen = root / "gen"
    gen.mkdir(parents=True)
    for entry in real.iterdir():
        if not entry.is_dir():
            continue
        if entry.name == "dialect-core":
            continue
        os.symlink(str(entry), str(gen / entry.name), target_is_directory=True)
    core_dir = gen / "dialect-core"
    core_dir.mkdir()
    if package_shape:
        pkg = core_dir / "dialect_core"
        pkg.mkdir()
        dest = pkg / "__init__.py"
    else:
        dest = core_dir / "dialect_core.py"
    dest.write_bytes(_real_core_file(real).read_bytes())
    return dest


@pytest.fixture
def clean_dialect_core():
    saved = sys.modules.pop("dialect_core", _MISSING)
    try:
        yield
    finally:
        sys.modules.pop("dialect_core", None)
        if saved is not _MISSING:
            sys.modules["dialect_core"] = saved


def test_flat_copy_loaded_from_repo_root_and_shared(tmp_path, clean_dialect_core):
    root = tmp_path / "R"
    expected = _build_root(root, package_shape=False)

    first = dialect_databricks.dialect(repo_root=str(root))
    core_after_first = sys.modules["dialect_core"]
    second = dialect_databricks.dialect(repo_root=str(root))
    core_after_second = sys.modules["dialect_core"]

    assert core_after_first is core_after_second
    assert Path(core_after_second.__file__).resolve() == expected.resolve()
    assert isinstance(first, core_after_second.BaseDialect)
    assert isinstance(second, core_after_second.BaseDialect)


def test_package_copy_loaded_from_repo_root(tmp_path, clean_dialect_core):
    root = tmp_path / "P"
    expected = _build_root(root, package_shape=True)

    result = dialect_databricks.dialect(repo_root=str(root))
    core = sys.modules["dialect_core"]

    assert Path(core.__file__).resolve() == expected.resolve()
    assert isinstance(result, core.BaseDialect)