# hotdocs-criterion: sha256:05e896b354b8b9b7153a77043d2abb8df34d50f80eb60ed73e268f9bdc97800e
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
    return next(p for p in Path(project_config.__file__).resolve().parents if p.name == "gen")


def _load_dmt_logging():
    gen = _gen_dir()
    base = gen / "dmt-logging"
    flat = base / "dmt_logging.py"
    path = flat if flat.is_file() else base / "dmt_logging" / "__init__.py"
    existing = sys.modules.get("dmt_logging")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "dmt_logging")


def test_ac_cfg_006_load_target_registers_secrets(tmp_path, monkeypatch):
    monkeypatch.delenv("VAR-DMT-TARGET", raising=False)
    monkeypatch.delenv("VAR-DMT-PROFILES-DIR", raising=False)

    dmt_logging = _load_dmt_logging()
    dmt_logging.reset()
    buf = io.StringIO()
    dmt_logging.configure(fmt="json", level="info", stream=buf)

    try:
        project_dir = tmp_path / "shop"
        project_dir.mkdir()
        (project_dir / "dmt_project.yml").write_text(
            "name: shop\nconfig-version: 1\n", encoding="utf-8"
        )
        profiles = (
            "shop:\n"
            "  target: prod\n"
            "  outputs:\n"
            "    prod:\n"
            "      type: postgres\n"
            "      schema: core\n"
            "      password: " + json.dumps("pw-Secret-77") + "\n"
            "      token: " + json.dumps("tok-Secret-88") + "\n"
        )
        (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")

        project = project_config.load_project(str(project_dir))
        tgt = project_config.load_target(
            project,
            profiles_dir=str(project_dir),
            target="prod",
            repo_root=str(_gen_dir().parent),
        )
        assert field(tgt, "target_name") == "prod"

        dmt_logging.log("info", "e", "pw-Secret-77 tok-Secret-88")

        output = buf.getvalue()
        lines = [ln for ln in output.splitlines() if ln.strip()]
        assert lines, "expected a logged line"
        matching = []
        for ln in lines:
            try:
                rec = json.loads(ln)
            except ValueError:
                continue
            if isinstance(rec, dict) and rec.get("event") == "e":
                matching.append(ln)
        assert matching, "expected a JSON log line with event 'e', got: " + repr(output)
        for ln in matching:
            assert "pw-Secret-77" not in ln
            assert "tok-Secret-88" not in ln
        assert "pw-Secret-77" not in output
        assert "tok-Secret-88" not in output
    finally:
        dmt_logging.reset()