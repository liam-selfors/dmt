# hotdocs-criterion: sha256:f8866f06827a049e7d596d5cbc79dee86cbfc32ad2b507ac040dc7e95a24617a
"""AC-ORA-012: how dialect-core is loaded by dialect_oracle.dialect()."""

import os
import shutil
import sys
from pathlib import Path

import pytest

import dialect_oracle


def _real_gen():
    return next(
        p for p in Path(dialect_oracle.__file__).resolve().parents if p.name == "gen"
    )


def _real_core_file(real):
    base = real / "dialect-core"
    flat = base / "dialect_core.py"
    if flat.is_file():
        return flat
    pkg = base / "dialect_core" / "__init__.py"
    assert pkg.is_file(), "real dialect-core module not found under " + str(base)
    return pkg


def _build_root(root, package_shape):
    real = _real_gen()
    core_src = _real_core_file(real)
    gen = root / "gen"
    gen.mkdir(parents=True)
    for child in sorted(real.iterdir()):
        if not child.is_dir():
            continue
        if child.name == "dialect-core":
            continue
        os.symlink(str(child), str(gen / child.name), target_is_directory=True)
    core_dir = gen / "dialect-core"
    core_dir.mkdir()
    if package_shape:
        pkg_dir = core_dir / "dialect_core"
        pkg_dir.mkdir()
        dest = pkg_dir / "__init__.py"
    else:
        dest = core_dir / "dialect_core.py"
    shutil.copyfile(str(core_src), str(dest))
    assert dest.read_bytes() == core_src.read_bytes()
    return root, dest


@pytest.fixture
def clean_dialect_core():
    missing = object()
    saved = sys.modules.pop("dialect_core", missing)
    try:
        yield
    finally:
        if saved is missing:
            sys.modules.pop("dialect_core", None)
        else:
            sys.modules["dialect_core"] = saved


def test_flat_copy_loaded_once_and_shared(tmp_path, clean_dialect_core):
    root, copy_path = _build_root(tmp_path / "R", package_shape=False)

    first = dialect_oracle.dialect(repo_root=str(root))
    assert "dialect_core" in sys.modules
    module_after_first = sys.modules["dialect_core"]

    second = dialect_oracle.dialect(repo_root=str(root))
    assert "dialect_core" in sys.modules
    module_after_second = sys.modules["dialect_core"]

    assert module_after_first is module_after_second

    core = module_after_second
    assert Path(core.__file__).resolve() == copy_path.resolve()
    assert isinstance(first, core.BaseDialect)
    assert isinstance(second, core.BaseDialect)


def test_package_copy_loaded(tmp_path, clean_dialect_core):
    root, copy_path = _build_root(tmp_path / "P", package_shape=True)

    result = dialect_oracle.dialect(repo_root=str(root))
    assert "dialect_core" in sys.modules
    core = sys.modules["dialect_core"]

    assert Path(core.__file__).resolve() == copy_path.resolve()
    assert isinstance(result, core.BaseDialect)