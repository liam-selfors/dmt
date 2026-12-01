# hotdocs-criterion: sha256:826a21f8cd27ec469b05d40971be9983d00398cc54f5838bb86e0cce30e4c705
import os

import compile_task


PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
)

MINIMAL_PROJECT = "name: shop\nconfig-version: 1\n"

LINT_CONFIG = (
    "lint:\n"
    "  rules:\n"
    "    require-primary-key: warn\n"
    "    require-description: 'off'\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root, project_yml):
    project_dir = os.path.join(str(root), "shop")
    _write(os.path.join(project_dir, "dmt_project.yml"), project_yml)
    _write(os.path.join(project_dir, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(project_dir, "models", "orders.yml"), MODEL_YML)
    return project_dir


def _clean_env(monkeypatch, tmp_path):
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET", "VAR-DMT-PROFILES-DIR", "VAR-DMT-TARGET"):
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.chdir(str(tmp_path))


def test_lint_default_config_reports_error_and_returns_1(tmp_path, monkeypatch, capsys):
    _clean_env(monkeypatch, tmp_path)
    project_dir = _make_project(tmp_path / "p1", MINIMAL_PROJECT)

    rc = compile_task.main(["lint", "--project-dir", project_dir])
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert rc == 1, output
    lines = output.splitlines()
    pk_lines = [l for l in lines if "require-primary-key" in l]
    desc_lines = [l for l in lines if "require-description" in l]
    assert pk_lines, output
    assert desc_lines, output
    assert any("entity.shop.orders" in l for l in pk_lines), output
    assert any("entity.shop.orders" in l for l in desc_lines), output
    assert any(l.strip().startswith("error require-primary-key entity.shop.orders") for l in pk_lines), output
    assert any(l.strip().startswith("warn require-description entity.shop.orders") for l in desc_lines), output


def test_lint_with_config_downgrades_and_returns_0(tmp_path, monkeypatch, capsys):
    _clean_env(monkeypatch, tmp_path)
    project_dir = _make_project(tmp_path / "p2", MINIMAL_PROJECT + LINT_CONFIG)

    rc = compile_task.main(["lint", "--project-dir", project_dir])
    captured = capsys.readouterr()
    output = captured.out + captured.err

    assert rc == 0, output
    lines = output.splitlines()
    assert not any(l.strip().startswith("warn require-description") or l.strip().startswith("error require-description") for l in lines), output
    assert not any(l.strip().startswith("error ") for l in lines), output