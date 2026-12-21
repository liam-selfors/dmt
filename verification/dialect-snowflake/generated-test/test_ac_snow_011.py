# hotdocs-criterion: sha256:48278234974d0221819cac5b6b9f3a4abb063dd6e520c787fe6dd1a6737dfbe8
"""AC-SNOW-011: dialect() loads dialect-core from <repo_root>/gen per the
glossary's "Dependency loading", in flat and package shapes, and reuses
the module already in sys.modules when it resolves to the same file."""

import os
import shutil
import sys
from pathlib import Path

import pytest

import dialect_snowflake


def _real_gen():
    return next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents
        if p.name == "gen"
    )


def _real_dialect_core_file(real):
    base = real / "dialect-core"
    flat = base / "dialect_core.py"
    if flat.is_file():
        return flat
    pkg = base / "dialect_core" / "__init__.py"
    assert pkg.is_file(), "real dialect-core module not found under " + str(base)
    return pkg


def _build_root(root, package_shape):
    real = _real_gen()
    gen = root / "gen"
    gen.mkdir(parents=True)
    for entry in real.iterdir():
        if entry.is_dir() and entry.name != "dialect-core":
            os.symlink(str(entry), str(gen / entry.name), target_is_directory=True)
    source = _real_dialect_core_file(real)
    if package_shape:
        dest_dir = gen / "dialect-core" / "dialect_core"
        dest_dir.mkdir(parents=True)
        dest = dest_dir / "__init__.py"
    else:
        dest_dir = gen / "dialect-core"
        dest_dir.mkdir(parents=True)
        dest = dest_dir / "dialect_core.py"
    shutil.copyfile(str(source), str(dest))
    assert dest.read_bytes() == source.read_bytes()
    return dest


@pytest.fixture
def isolated_dialect_core():
    saved = sys.modules.pop("dialect_core", None)
    try:
        yield
    finally:
        if saved is not None:
            sys.modules["dialect_core"] = saved
        else:
            sys.modules.pop("dialect_core", None)


def test_flat_copy_loaded_from_repo_root_and_reused(tmp_path, isolated_dialect_core):
    R = tmp_path / "R"
    expected = _build_root(R, package_shape=False)

    first = dialect_snowflake.dialect(repo_root=str(R))
    assert "dialect_core" in sys.modules
    module_after_first = sys.modules["dialect_core"]

    second = dialect_snowflake.dialect(repo_root=str(R))
    module_after_second = sys.modules["dialect_core"]

    assert module_after_first is module_after_second
    assert Path(module_after_second.__file__).resolve() == expected.resolve()

    base = module_after_second.BaseDialect
    assert isinstance(first, base)
    assert isinstance(second, base)


def test_package_copy_loaded_from_repo_root(tmp_path, isolated_dialect_core):
    P = tmp_path / "P"
    expected = _build_root(P, package_shape=True)

    result = dialect_snowflake.dialect(repo_root=str(P))
    assert "dialect_core" in sys.modules
    module = sys.modules["dialect_core"]

    assert Path(module.__file__).resolve() == expected.resolve()
    assert isinstance(result, module.BaseDialect)