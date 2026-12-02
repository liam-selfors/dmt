# hotdocs-criterion: sha256:c8ec618c5a714db8b536a743767999fa5fbac80ef6f693c62b543dc6ab56ac8b
import importlib.util
import io
import json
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


def _load_dmt_logging():
    base = _gen_dir() / "dmt-logging"
    flat = base / "dmt_logging.py"
    path = flat if flat.is_file() else base / "dmt_logging" / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get("dmt_logging")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "dmt_logging")


def test_ac_cfg_006_load_target_registers_secrets(tmp_path):
    dmt_logging = _load_dmt_logging()
    repo_root = str(_gen_dir().parent)

    dmt_logging.reset()
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", level="info", stream=buf)

    try:
        project_dir = tmp_path / "shop"
        project_dir.mkdir()
        (project_dir / "dmt_project.yml").write_text(
            "name: shop\nconfig-version: 1\n", encoding="utf-8"
        )
        profiles_text = (
            "shop:\n"
            "  target: prod\n"
            "  outputs:\n"
            "    prod:\n"
            "      type: postgres\n"
            "      schema: core\n"
            "      password: " + json.dumps("pw-Secret-77") + "\n"
            "      token: " + json.dumps("tok-Secret-88") + "\n"
        )
        (project_dir / "profiles.yml").write_text(profiles_text, encoding="utf-8")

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
        lines = [line for line in output.splitlines() if line.strip()]
        assert lines, "expected a logged line in the buffer"
        logged = lines[-1]
        record = json.loads(logged)
        assert record["event"] == "e"
        assert "pw-Secret-77" not in logged
        assert "tok-Secret-88" not in logged
        assert "pw-Secret-77" not in output
        assert "tok-Secret-88" not in output
    finally:
        dmt_logging.reset()