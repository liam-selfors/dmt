# hotdocs-criterion: sha256:b54e461fc55bba6f13fed04f3cae25c0d083022dc2bc60136dab9a5215660606
"""AC-MAN-006: new_metadata() and dmt_version() (R-MAN-006, D14)."""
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


SLUG = "manifest-types"


def _original_file():
    return Path(manifest_types.__file__).resolve()


def _original_gen():
    for p in _original_file().parents:
        if p.name == "gen":
            return p
    return None


def _relative_path_under_gen():
    gen = _original_gen()
    src = _original_file()
    if gen is not None:
        rel = src.relative_to(gen)
        # Keep the slug directory exactly "manifest-types".
        if rel.parts and rel.parts[0] == SLUG:
            return rel
    if src.name == "__init__.py":
        return Path(SLUG) / "manifest_types" / "__init__.py"
    return Path(SLUG) / "manifest_types.py"


def _make_copy(root, name, version):
    root.mkdir(parents=True, exist_ok=True)
    pyproject = (
        "[project]\n"
        + "name = " + repr(name) + "\n"
        + "version = " + repr(version) + "\n"
    )
    (root / "pyproject.toml").write_text(pyproject, encoding="utf-8")
    gen_dir = root / "gen"
    gen_dir.mkdir(parents=True, exist_ok=True)

    # Make the module's own dependencies reachable from this tool root too,
    # so a dependency loaded at import time resolves under the copy.
    orig_gen = _original_gen()
    if orig_gen is not None and orig_gen.is_dir():
        for child in orig_gen.iterdir():
            if child.is_dir() and child.name != SLUG and child.name != "__pycache__":
                dest = gen_dir / child.name
                if not dest.exists():
                    shutil.copytree(
                        child, dest, ignore=shutil.ignore_patterns("__pycache__")
                    )

    rel = _relative_path_under_gen()
    dest_file = gen_dir / rel
    dest_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_original_file(), dest_file)
    return dest_file


def _expected_fallback_version():
    try:
        return importlib.metadata.version("biform-dmt")
    except importlib.metadata.PackageNotFoundError:
        return "0+unknown"


def _assert_uuid4(value):
    assert isinstance(value, str)
    parsed = uuid.UUID(value)
    assert parsed.version == 4
    assert str(parsed) == value.lower()


def test_ac_man_006_new_metadata_and_dmt_version(tmp_path):
    file_a = _make_copy(tmp_path / "a", "biform-dmt", "9.9.9a1")
    file_b = _make_copy(tmp_path / "b", "other", "1.0")

    suffix = uuid.uuid4().hex
    name_a = "manifest_types_ac_man_006_a_" + suffix
    name_b = "manifest_types_ac_man_006_b_" + suffix

    try:
        mod_a = load_module(str(file_a), name_a)
        mod_b = load_module(str(file_b), name_b)

        meta1 = mod_a.new_metadata()
        meta2 = mod_a.new_metadata()

        ts_re = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        for meta in (meta1, meta2):
            assert field(meta, "dmt_schema_version") == 1
            assert field(meta, "dmt_version") == "9.9.9a1"
            generated_at = field(meta, "generated_at")
            assert isinstance(generated_at, str)
            assert ts_re.match(generated_at), generated_at
            _assert_uuid4(field(meta, "invocation_id"))

        assert field(meta1, "invocation_id") != field(meta2, "invocation_id")

        assert mod_a.dmt_version() == "9.9.9a1"
        assert mod_b.dmt_version() == _expected_fallback_version()
    finally:
        sys.modules.pop(name_a, None)
        sys.modules.pop(name_b, None)

    text = _original_file().read_text(encoding="utf-8")
    match = re.search(r"\d+\.\d+\.\d+(a|b|rc)\d+", text)
    assert match is None, match.group(0) if match else None