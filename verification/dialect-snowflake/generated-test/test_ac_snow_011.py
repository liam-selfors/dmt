# hotdocs-criterion: sha256:556ac48445558b021dd0f59db3e86a16d48eaf0e49de1d2f725325514982c087
import shutil
import sys
from pathlib import Path

import pytest

import dialect_snowflake


def _real_gen():
    return next(
        p for p in Path(dialect_snowflake.__file__).resolve().parents if p.name == "gen"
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
        (gen / entry.name).symlink_to(entry, target_is_directory=True)
    core_dir = gen / "dialect-core"
    core_dir.mkdir()
    src = _real_core_file(real)
    if package_shape:
        pkg = core_dir / "dialect_core"
        pkg.mkdir()
        dest = pkg / "__init__.py"
    else:
        dest = core_dir / "dialect_core.py"
    dest.write_bytes(src.read_bytes())
    return dest


@pytest.fixture
def isolated_dialect_core():
    sentinel = object()
    saved = sys.modules.pop("dialect_core", sentinel)
    try:
        yield
    finally:
        sys.modules.pop("dialect_core", None)
        if saved is not sentinel:
            sys.modules["dialect_core"] = saved


def test_flat_copy_is_loaded_and_reused(tmp_path, isolated_dialect_core):
    R = tmp_path / "R"
    dest = _build_root(R, package_shape=False)

    d1 = dialect_snowflake.dialect(repo_root=str(R))
    mod1 = sys.modules["dialect_core"]
    assert isinstance(d1, mod1.BaseDialect)
    assert Path(mod1.__file__).resolve() == dest.resolve()
    assert Path(mod1.__file__).resolve() == (
        R / "gen" / "dialect-core" / "dialect_core.py"
    ).resolve()

    d2 = dialect_snowflake.dialect(repo_root=str(R))
    mod2 = sys.modules["dialect_core"]
    assert mod2 is mod1
    assert isinstance(d2, mod2.BaseDialect)
    assert isinstance(d1, mod2.BaseDialect)
    assert Path(mod2.__file__).resolve() == dest.resolve()


def test_package_copy_is_loaded(tmp_path, isolated_dialect_core):
    P = tmp_path / "P"
    dest = _build_root(P, package_shape=True)

    d = dialect_snowflake.dialect(repo_root=str(P))
    mod = sys.modules["dialect_core"]
    assert isinstance(d, mod.BaseDialect)
    assert Path(mod.__file__).resolve() == dest.resolve()
    assert Path(mod.__file__).resolve() == (
        P / "gen" / "dialect-core" / "dialect_core" / "__init__.py"
    ).resolve()