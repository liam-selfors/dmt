# hotdocs-criterion: sha256:9aec41143dfa2b77857ef4e8a73a35d1ca81f09bea6ab9900e19e168838e3f09
import importlib.util
import io
import os
import sys
from pathlib import Path

import project_config


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(project_config.__file__).resolve().parents if p.name == "gen"
    )


def _dmt_logging_path(gen):
    base = gen / "dmt-logging"
    flat = base / "dmt_logging.py"
    if flat.is_file():
        return flat
    return base / "dmt_logging" / "__init__.py"


def _get_dmt_logging():
    gen = _gen_dir()
    path = _dmt_logging_path(gen).resolve()
    existing = sys.modules.get("dmt_logging")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing, gen
    return load_module(str(path), "dmt_logging"), gen


def test_ac_cfg_006_credentials_registered_as_secrets(tmp_path):
    dmt_logging, gen = _get_dmt_logging()
    repo_root = str(gen.parent)

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    profiles_text = (
        "shop:\n"
        + "  target: prod\n"
        + "  outputs:\n"
        + "    prod:\n"
        + "      type: postgres\n"
        + "      schema: core\n"
        + "      host: localhost\n"
        + "      port: 5432\n"
        + "      user: shop_user\n"
        + "      dbname: shopdb\n"
        + "      password: "
        + repr("pw-Secret-77")
        + "\n"
        + "      token: "
        + repr("tok-Secret-88")
        + "\n"
    )
    (project_dir / "profiles.yml").write_text(profiles_text, encoding="utf-8")

    buf = io.StringIO()
    dmt_logging.reset()
    try:
        dmt_logging.configure(fmt="json", stream=buf)

        project = project_config.load_project(str(project_dir))
        target = project_config.load_target(
            project,
            profiles_dir=str(project_dir),
            target="prod",
            repo_root=repo_root,
        )
        assert field(target, "target_name") == "prod"
        assert field(target, "type") == "postgres"

        dmt_logging.log("info", "e", "pw-Secret-77 tok-Secret-88")
        output = buf.getvalue()
    finally:
        dmt_logging.reset()

    lines = [line for line in output.splitlines() if line.strip()]
    assert lines, "expected a logged line"
    logged = lines[-1]
    assert "pw-Secret-77" not in logged
    assert "tok-Secret-88" not in logged
    assert "pw-Secret-77" not in output
    assert "tok-Secret-88" not in output