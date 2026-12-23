# hotdocs-criterion: sha256:7359d01ca9d92a936383a3728ebdf32c93ff174ce29f2d03b2955b621d2aa1b5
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
    dest_dir = root / "gen" / "manifest-types"
    dest_dir.mkdir(parents=True)
    dest = dest_dir / "manifest_types.py"
    shutil.copyfile(str(Path(manifest_types.__file__).resolve()), str(dest))
    _write_pyproject(root, name, version)
    return dest


def _is_uuid4(s):
    if not isinstance(s, str):
        return False
    try:
        u = uuid.UUID(s)
    except (ValueError, AttributeError, TypeError):
        return False
    return u.version == 4 and str(u) == s.lower()


def test_ac_man_006(tmp_path):
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    path_a = _make_copy(root_a, "biform-dmt", "9.9.9a1")
    path_b = _make_copy(root_b, "other", "1.0")

    suffix = uuid.uuid4().hex
    name_a = "manifest_types_copy_a_" + suffix
    name_b = "manifest_types_copy_b_" + suffix
    try:
        mod_a = load_module(str(path_a), name_a)
        mod_b = load_module(str(path_b), name_b)

        m1 = mod_a.new_metadata()
        m2 = mod_a.new_metadata()

        ts_re = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        for m in (m1, m2):
            assert field(m, "dmt_schema_version") == 1
            assert field(m, "dmt_version") == "9.9.9a1"
            generated_at = field(m, "generated_at")
            assert isinstance(generated_at, str)
            assert ts_re.match(generated_at), generated_at
            assert _is_uuid4(field(m, "invocation_id")), field(m, "invocation_id")

        assert field(m1, "invocation_id") != field(m2, "invocation_id")

        assert mod_a.dmt_version() == "9.9.9a1"

        try:
            expected_b = importlib.metadata.version("biform-dmt")
        except importlib.metadata.PackageNotFoundError:
            expected_b = "0+unknown"
        assert mod_b.dmt_version() == expected_b
    finally:
        sys.modules.pop(name_a, None)
        sys.modules.pop(name_b, None)

    source = Path(manifest_types.__file__).resolve().read_text(encoding="utf-8")
    assert re.search(r"\d+\.\d+\.\d+(a|b|rc)\d+", source) is None