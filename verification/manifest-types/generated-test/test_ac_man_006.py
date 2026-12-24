# hotdocs-criterion: sha256:530e7a346420a1e43398c2ece66368abae99acc5175f9954bda503e1247b022d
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


def _make_copy(root, name, version):
    target_dir = root / "gen" / "manifest-types"
    target_dir.mkdir(parents=True)
    target = target_dir / "manifest_types.py"
    shutil.copyfile(str(Path(manifest_types.__file__).resolve()), str(target))
    (root / "pyproject.toml").write_text(
        "[project]\n"
        + "name = " + '"' + name + '"' + "\n"
        + "version = " + '"' + version + '"' + "\n",
        encoding="utf-8",
    )
    return target


def _is_uuid4(s):
    if not isinstance(s, str):
        return False
    try:
        u = uuid.UUID(s)
    except (ValueError, AttributeError, TypeError):
        return False
    return u.version == 4 and str(u) == s.lower()


def _expected_installed():
    try:
        return importlib.metadata.version("biform-dmt")
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


def test_ac_man_006_new_metadata_and_dmt_version(tmp_path):
    root_a = tmp_path / "a"
    root_b = tmp_path / "b"
    path_a = _make_copy(root_a, "biform-dmt", "9.9.9a1")
    path_b = _make_copy(root_b, "other", "1.0")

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
            assert _is_uuid4(field(m, "invocation_id")), field(m, "invocation_id")
        assert field(m1, "invocation_id") != field(m2, "invocation_id")

        assert mod_a.dmt_version() == "9.9.9a1"
        assert mod_b.dmt_version() == _expected_installed()
    finally:
        sys.modules.pop(name_a, None)
        sys.modules.pop(name_b, None)


def test_ac_man_006_no_release_version_in_code():
    text = Path(manifest_types.__file__).resolve().read_text(encoding="utf-8")
    match = re.search(r"\d+\.\d+\.\d+(a|b|rc)\d+", text)
    assert match is None, match.group(0) if match else None