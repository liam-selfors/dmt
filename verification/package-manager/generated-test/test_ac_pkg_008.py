# hotdocs-criterion: sha256:5cdb10676433481b239e77187537a22cde9ff312552bf1d5128690d42c64f0d6
import importlib.util
import json
import os
import sys
import threading
from pathlib import Path

import package_manager


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_project_config():
    gen = next(p for p in Path(package_manager.__file__).resolve().parents if p.name == "gen")
    base = gen / "project-config"
    flat = base / "project_config.py"
    path = flat if flat.is_file() else base / "project_config" / "__init__.py"
    existing = sys.modules.get("project_config")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "project_config")


def test_failed_clone_error_redacts_userinfo_and_does_not_hang(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    packages = {"packages": [{"git": "https://u:tok@127.0.0.1:9/x.git", "revision": "v1"}]}
    (project_dir / "packages.yml").write_text(json.dumps(packages) + "\n")

    project_config = _load_project_config()
    project = project_config.load_project(str(project_dir))

    outcome = {}

    def run():
        try:
            outcome["result"] = package_manager.install(project)
        except BaseException as exc:  # noqa: BLE001
            outcome["error"] = exc

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(60)
    assert not worker.is_alive(), "install did not finish within 60 seconds"

    assert "result" not in outcome, "install unexpectedly succeeded"
    error = outcome.get("error")
    assert isinstance(error, package_manager.PackageError), repr(error)

    message = str(error)
    assert "https://127.0.0.1:9/x.git" in message, message
    assert "tok" not in message, message
    assert "u:" not in message, message