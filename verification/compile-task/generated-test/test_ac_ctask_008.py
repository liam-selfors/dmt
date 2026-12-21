# hotdocs-criterion: sha256:389f749e16187ad064f3798894c44a3f74ccecabaa73777212651e549e7bdd02
import os

import compile_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

LINT_YML = (
    "lint:\n"
    "  rules:\n"
    "    require-primary-key: warn\n"
    "    require-description: 'off'\n"
)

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
    "      - name: amount\n"
    "        type: integer\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project_dir = os.path.join(str(root), "shop")
    os.makedirs(project_dir, exist_ok=True)
    _write(os.path.join(project_dir, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(project_dir, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(project_dir, "models", "orders.yml"), MODEL_YML)
    os.makedirs(os.path.join(project_dir, "fixtures"), exist_ok=True)
    return project_dir


def _run_lint(project_dir):
    return compile_task.main(
        ["lint", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )


def test_ac_ctask_008_lint_exit_codes_follow_configured_severities(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir = _make_project(tmp_path)

    # First run: default lint configuration.
    rc1 = _run_lint(project_dir)
    out1 = capsys.readouterr().out
    lines1 = out1.splitlines()

    assert rc1 == 1, out1
    assert any(
        line.startswith("error require-primary-key entity.shop.orders")
        for line in lines1
    ), out1
    assert any(
        line.startswith("warn require-description entity.shop.orders")
        for line in lines1
    ), out1

    # Second run: lint config downgrades require-primary-key and disables
    # require-description.
    _write(
        os.path.join(project_dir, "dmt_project.yml"), PROJECT_YML + LINT_YML
    )
    rc2 = _run_lint(project_dir)
    out2 = capsys.readouterr().out

    assert rc2 == 0, out2