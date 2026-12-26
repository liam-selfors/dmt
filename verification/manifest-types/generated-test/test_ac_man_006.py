# hotdocs-criterion: sha256:4ba8865cd17339c84335a61f583e286a327170581b80d362b8bcabae80188c9d
import importlib.metadata
import importlib.util
import re
import shutil
import sys
import uuid
from pathlib import Path

import manifest_types


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_pyproject(root, name, version):
    text = (
        "[project]\n"
        + "name = " + repr(name) + "\n"
        + "version = " + repr(version) + "\n"
    )
    (root / "pyproject.toml").write_text(text, encoding="utf-8")


def _make_copy(root, name, version):
    target_dir = root / "gen" / "manifest-types"
    target_dir.mkdir(parents=True)
    src = Path(manifest_types.__file__).resolve()
    dest = target_dir / "manifest_types.py"
    shutil.copyfile(str(src), str(dest))
    _write_pyproject(root, name, version)
    return dest


def _expected_installed():
    try:
        return importlib.metadata.version("biform-dmt")
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


def _assert_uuid4(value):
    assert isinstance(value, str)
    parsed = uuid.UUID(value)
    assert parsed.version == 4
    assert str(parsed) == value.lower()


def test_ac_man_006(tmp_path):
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    path_a = _make_copy(root_a, "biform-dmt", "9.9.9a1")
    path_b = _make_copy(root_b, "other", "1.0")

    name_a = "manifest_types_ac_man_006_copy_a"
    name_b = "manifest_types_ac_man_006_copy_b"
    try:
        mod_a = load_module(str(path_a), name_a)
        mod_b = load_module(str(path_b), name_b)

        meta1 = mod_a.new_metadata()
        meta2 = mod_a.new_metadata()

        stamp_re = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        for meta in (meta1, meta2):
            assert field(meta, "dmt_schema_version") == 1
            assert field(meta, "dmt_version") == "9.9.9a1"
            generated_at = field(meta, "generated_at")
            assert isinstance(generated_at, str)
            assert stamp_re.match(generated_at), generated_at
            _assert_uuid4(field(meta, "invocation_id"))

        assert field(meta1, "invocation_id") != field(meta2, "invocation_id")

        assert mod_a.dmt_version() == "9.9.9a1"
        assert mod_b.dmt_version() == _expected_installed()
    finally:
        sys.modules.pop(name_a, None)
        sys.modules.pop(name_b, None)

    module_text = Path(manifest_types.__file__).read_text(encoding="utf-8")
    assert re.search(r"\d+\.\d+\.\d+(a|b|rc)\d+", module_text) is None