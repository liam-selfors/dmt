# hotdocs-criterion: sha256:068ca3cd5354e73a0586f827ef85901e8b02fa0098b0c12766c6fa2273e70881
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


def write_pyproject(root, name, version):
    text = (
        "[project]\n"
        + "name = " + '"' + name + '"' + "\n"
        + "version = " + '"' + version + '"' + "\n"
    )
    (root / "pyproject.toml").write_text(text, encoding="utf-8")


def make_copy(root, name, version):
    src = Path(manifest_types.__file__).resolve()
    dest_dir = root / "gen" / "manifest-types"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / src.name
    shutil.copyfile(str(src), str(dest))
    write_pyproject(root, name, version)
    return dest


def is_uuid4(s):
    if not isinstance(s, str):
        return False
    try:
        u = uuid.UUID(s)
    except (ValueError, TypeError, AttributeError):
        return False
    return u.version == 4 and str(u) == s.lower()


def expected_installed_version():
    try:
        return importlib.metadata.version("biform-dmt")
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


def test_ac_man_006_metadata_and_version(tmp_path):
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    path_a = make_copy(root_a, "biform-dmt", "9.9.9a1")
    path_b = make_copy(root_b, "other", "1.0")

    name_a = "manifest_types_ac_man_006_copy_a"
    name_b = "manifest_types_ac_man_006_copy_b"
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
            assert is_uuid4(field(m, "invocation_id")), field(m, "invocation_id")

        assert field(m1, "invocation_id") != field(m2, "invocation_id")

        assert mod_a.dmt_version() == "9.9.9a1"
        assert mod_b.dmt_version() == expected_installed_version()

        # The version is worked out once per process (#59).
        write_pyproject(root_a, "biform-dmt", "9.9.9a2")
        assert mod_a.dmt_version() == "9.9.9a1"
        assert field(mod_a.new_metadata(), "dmt_version") == "9.9.9a1"
    finally:
        sys.modules.pop(name_a, None)
        sys.modules.pop(name_b, None)


def test_ac_man_006_no_release_version_in_code():
    text = Path(manifest_types.__file__).read_text(encoding="utf-8")
    assert re.search(r"\d+\.\d+\.\d+(a|b|rc)\d+", text) is None