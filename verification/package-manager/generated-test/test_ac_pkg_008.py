# hotdocs-criterion: sha256:22f053e6a7ff94684250fe951fd69f865538db177b97cf910241c66e44188d88
import importlib.util
import json
import sys
import threading
import time
from pathlib import Path

import pytest

import package_manager


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_project_config_module():
    gen = next(
        p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def test_ac_pkg_008_userinfo_removed_from_error(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    packages = {
        "packages": [
            {"git": "https://u:tok@127.0.0.1:9/x.git", "revision": "v1"}
        ]
    }
    (project_dir / "packages.yml").write_text(json.dumps(packages) + "\n", encoding="utf-8")

    project_config = _load_project_config_module()
    project = project_config.load_project(str(project_dir))

    outcome = {}

    def run():
        try:
            outcome["result"] = package_manager.install(project)
        except BaseException as exc:  # noqa: BLE001
            outcome["error"] = exc

    start = time.monotonic()
    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(timeout=60)
    elapsed = time.monotonic() - start

    assert not worker.is_alive(), "install did not finish within 60 seconds"
    assert elapsed < 60

    assert "error" in outcome, "install did not raise; returned " + repr(outcome.get("result"))
    error = outcome["error"]
    assert isinstance(error, package_manager.PackageError), (
        "expected PackageError, got " + repr(error)
    )

    message = str(error)
    assert "https://127.0.0.1:9/x.git" in message, message
    assert "tok" not in message, message
    assert "u:" not in message, message