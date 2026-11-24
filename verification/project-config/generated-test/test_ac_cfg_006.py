# hotdocs-criterion: sha256:8b6c9b9661117607cc48882ff9715378ab281e8765cf294de8a9f06fdb6bbce2
import importlib.util
import io
import json
import sys
from pathlib import Path

import project_config


SHARED_KEY = "_ac_cfg_006_shared_dmt_logging"


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _real_dmt_logging_path():
    gen = next(p for p in Path(project_config.__file__).resolve().parents if p.name == "gen")
    base = gen / "dmt-logging"
    flat = base / "dmt_logging.py"
    if flat.is_file():
        return flat
    return base / "dmt_logging" / "__init__.py"


def _write_shim(repo_root, real_path):
    # A flat-shape module under <repo_root>/gen/dmt-logging/ that re-exports
    # the one shared instance of the real dmt-logging, so the secret set that
    # load_target registers into is the same one the test logs through.
    shim_dir = repo_root / "gen" / "dmt-logging"
    shim_dir.mkdir(parents=True)
    src = (
        "import importlib.util\n"
        "import sys\n"
        "\n"
        "_KEY = " + repr(SHARED_KEY) + "\n"
        "_PATH = " + repr(str(real_path)) + "\n"
        "_real = sys.modules.get(_KEY)\n"
        "if _real is None:\n"
        "    _spec = importlib.util.spec_from_file_location(_KEY, _PATH)\n"
        "    _real = importlib.util.module_from_spec(_spec)\n"
        "    sys.modules[_KEY] = _real\n"
        "    _spec.loader.exec_module(_real)\n"
        "\n"
        "\n"
        "def configure(*, fmt=None, level='info', stream=None, log_path=None):\n"
        "    return _real.configure(fmt=fmt, level=level, stream=stream, log_path=log_path)\n"
        "\n"
        "\n"
        "def log(level, event, msg, **fields):\n"
        "    return _real.log(level, event, msg, **fields)\n"
        "\n"
        "\n"
        "def register_secret(value):\n"
        "    return _real.register_secret(value)\n"
        "\n"
        "\n"
        "def redact(text):\n"
        "    return _real.redact(text)\n"
        "\n"
        "\n"
        "def invocation_id():\n"
        "    return _real.invocation_id()\n"
        "\n"
        "\n"
        "def reset():\n"
        "    return _real.reset()\n"
    )
    (shim_dir / "dmt_logging.py").write_text(src, encoding="utf-8")


def test_ac_cfg_006_credentials_registered_as_secrets(tmp_path, monkeypatch):
    real_path = _real_dmt_logging_path()
    assert real_path.is_file()

    sys.modules.pop(SHARED_KEY, None)
    real_logging = load_module(str(real_path), SHARED_KEY)

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    _write_shim(repo_root, real_path)

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: prod\n"
        "  outputs:\n"
        "    prod:\n"
        "      type: postgres\n"
        "      schema: core\n"
        "      password: \"pw-Secret-77\"\n"
        "      token: \"tok-Secret-88\"\n",
        encoding="utf-8",
    )

    for name in ("DMT_PROFILES_DIR", "DMT_TARGET"):
        monkeypatch.delenv(name, raising=False)

    buf = io.StringIO()
    try:
        real_logging.reset()
        real_logging.configure(fmt="json", stream=buf)

        project = project_config.load_project(str(project_dir))
        target = project_config.load_target(
            project,
            profiles_dir=str(project_dir),
            target="prod",
            repo_root=str(repo_root),
        )
        assert field(target, "target_name") == "prod"

        real_logging.log("info", "e", "pw-Secret-77 tok-Secret-88")

        output = buf.getvalue()
        lines = [line for line in output.splitlines() if line.strip()]
        assert lines, "expected a logged line"
        logged = lines[-1]
        record = json.loads(logged)
        assert record["event"] == "e"
        assert "pw-Secret-77" not in logged
        assert "tok-Secret-88" not in logged
        assert "pw-Secret-77" not in output
        assert "tok-Secret-88" not in output
    finally:
        try:
            real_logging.reset()
        finally:
            sys.modules.pop(SHARED_KEY, None)