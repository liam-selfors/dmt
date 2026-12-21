# hotdocs-criterion: sha256:3122e34f887c83261a264610a8f4b83fad2f897963aa0d71cdde2050e80c6b5b
"""AC-CTASK-008: `dmt lint` prints findings and exits 1 on an error finding,
and honours the project's lint config (exit 0 when no error remains)."""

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
    "      - name: id\n"
    "        type: integer\n"
    "      - name: amount\n"
    "        type: integer\n"
)

MINIMAL_PROJECT = "name: shop\nconfig-version: 1\n"

LINT_CONFIG = (
    "lint:\n"
    "  rules:\n"
    "    require-primary-key: warn\n"
    "    require-description: \"off\"\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root, extra_project_text=""):
    root = str(root)
    _write(os.path.join(root, "dmt_project.yml"), MINIMAL_PROJECT + extra_project_text)
    _write(os.path.join(root, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(root, "models", "orders.yml"), MODEL_YML)
    os.makedirs(os.path.join(root, "fixtures"), exist_ok=True)
    return root


def _clear_env(monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


def test_lint_reports_findings_and_returns_1_on_error(tmp_path, monkeypatch, capsys):
    _clear_env(monkeypatch)
    project_dir = _make_project(tmp_path / "shop")
    monkeypatch.chdir(project_dir)

    rc = compile_task.main(
        ["lint", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err
    lines = output.splitlines()

    assert rc == 1, output
    pk_lines = [l for l in lines if "require-primary-key" in l]
    desc_lines = [l for l in lines if "require-description" in l]
    assert pk_lines, output
    assert desc_lines, output
    assert any("entity.shop.orders" in l and "error" in l for l in pk_lines), output
    assert any("entity.shop.orders" in l and "warn" in l for l in desc_lines), output


def test_lint_with_config_downgrades_and_returns_0(tmp_path, monkeypatch, capsys):
    _clear_env(monkeypatch)
    project_dir = _make_project(tmp_path / "shop", LINT_CONFIG)
    monkeypatch.chdir(project_dir)

    rc = compile_task.main(
        ["lint", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert rc == 0, output