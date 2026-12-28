# hotdocs-criterion: sha256:736c1d5c167da52be0737179ca4b68bc04b53f746cca1d24ee0ad27a28dd963c
import importlib.util
import os
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


def _catalog(platform):
    mt = _manifest_types()
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {},
    }
    if platform is not None:
        d["platform"] = platform
    m = mt.manifest_from_dict(d)
    if platform is None:
        assert getattr(m, "platform", None) is None
    else:
        assert m.platform == platform
    return m


def test_ac_rev_017_no_postgres_platform_yields_no_extension_lines():
    views_only = _catalog(
        {"views": [{"schema": "main", "name": "v", "kind": "view"}]}
    )
    no_platform = _catalog(None)

    assert list(reverse_engineer.installed_extensions(views_only)) == []
    assert list(reverse_engineer.installed_extensions(no_platform)) == []