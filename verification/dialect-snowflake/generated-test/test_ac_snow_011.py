# hotdocs-criterion: sha256:3e6e263c2485b10a4f24f72ea4a9c0d5d564f681a7f5165041d02dc7ba8c116f
import shutil
import sys
from pathlib import Path

import pytest

import dialect_snowflake


_MISSING = object()


def _real_gen():
    return next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
    )


def _build_root(base, package_shape):
    real = _real_gen()
    root = base
    gen = root / "gen"
    gen.mkdir(parents=True)
    for entry in sorted(real.iterdir()):
        if not entry.is_dir():
            continue
        if entry.name == "dialect-core":
            continue
        (gen / entry.name).symlink_to(entry.resolve(), target_is_directory=True)
    real_core = real / "dialect-core"
    flat_src = real_core / "dialect_core.py"
    if not flat_src.is_file():
        flat_src = real_core / "dialect_core" / "__init__.py"
    assert flat_src.is_file(), "real dialect_core module not found"
    core_dir = gen / "dialect-core"
    core_dir.mkdir()
    if package_shape:
        pkg = core_dir / "dialect_core"
        pkg.mkdir()
        target = pkg / "__init__.py"
    else:
        target = core_dir / "dialect_core.py"
    shutil.copyfile(str(flat_src), str(target))
    return root, target


@pytest.fixture
def isolated_dialect_core():
    saved = sys.modules.pop("dialect_core", _MISSING)
    try:
        yield
    finally:
        sys.modules.pop("dialect_core", None)
        if saved is not _MISSING:
            sys.modules["dialect_core"] = saved


def test_flat_copy_is_loaded_once_and_shared(tmp_path, isolated_dialect_core):
    root, module_file = _build_root(tmp_path / "R", package_shape=False)

    first = dialect_snowflake.dialect(repo_root=str(root))
    assert "dialect_core" in sys.modules
    core_after_first = sys.modules["dialect_core"]

    second = dialect_snowflake.dialect(repo_root=str(root))
    core_after_second = sys.modules["dialect_core"]

    assert core_after_second is core_after_first
    assert Path(core_after_second.__file__).resolve() == module_file.resolve()
    assert isinstance(first, core_after_second.BaseDialect)
    assert isinstance(second, core_after_second.BaseDialect)


def test_package_copy_is_loaded(tmp_path, isolated_dialect_core):
    root, module_file = _build_root(tmp_path / "P", package_shape=True)

    result = dialect_snowflake.dialect(repo_root=str(root))
    assert "dialect_core" in sys.modules
    core = sys.modules["dialect_core"]

    assert Path(core.__file__).resolve() == module_file.resolve()
    assert isinstance(result, core.BaseDialect)