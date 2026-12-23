# hotdocs-criterion: sha256:ba4b21d430d8ee62ad623d002f02482771c022a9eaf0107118e1ca5bc07539a1
import json
import re
from pathlib import Path

import pytest

import deploy_task


HOOK_SQL = "ALTER TABLE main.customer ADD COLUMN extra INTEGER"

MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_project(root, with_hook):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    project_yml = "name: shop\nconfig-version: 1\n"
    if with_hook:
        project_yml += "on-apply-end: [" + json.dumps(HOOK_SQL) + "]\n"
    (root / "dmt_project.yml").write_text(project_yml)
    db_path = str(root / "dev.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (root / "profiles.yml").write_text(profiles)
    models = root / "models"
    models.mkdir(exist_ok=True)
    (models / "customer.yml").write_text(MODEL_YAML)
    return str(root), db_path


def read_run_results(project_dir):
    path = Path(project_dir) / "target" / "run_results.json"
    assert path.is_file(), "run_results.json not written"
    return json.loads(path.read_text())


def latest_audit_status(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE lower(table_name) = 'dmt_audit'"
        ).fetchall()
        assert rows, "dmt_audit table not found"
        schema = rows[0][0]
        result = con.execute(
            'SELECT status FROM "' + schema + '".dmt_audit '
            "ORDER BY started_at DESC NULLS LAST, finished_at DESC NULLS LAST LIMIT 1"
        ).fetchall()
        assert result, "dmt_audit has no rows"
        return result[0][0]
    finally:
        con.close()


@pytest.fixture
def env(tmp_path, monkeypatch):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_apply_converges_on_plain_project(env, monkeypatch, capsys):
    project_dir, _ = make_project(env / "plain", with_hook=False)
    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Converged: a fresh plan has no changes." in out
    assert "did not converge" not in out
    assert read_run_results(project_dir)["status"] == "success"


def test_apply_reports_non_convergence(env, monkeypatch, capsys):
    project_dir, db_path = make_project(env / "hooked", with_hook=True)
    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr().out
    assert rc == 1, out
    header = "Apply did not converge: a fresh plan still has 1 change(s):"
    assert header in out, out
    lines = out.splitlines()
    idx = next(i for i, line in enumerate(lines) if header in line)
    group_lines = [
        line for line in lines[idx + 1:] if re.match(r"^  \[\d+(-\d+)?\] ", line)
    ]
    assert len(group_lines) == 1, out
    group_line = lines[idx + 1]
    assert re.match(r"^  \[1(-\d+)?\] ", group_line), group_line
    assert "extra" in group_line, group_line
    assert "Converged: a fresh plan has no changes." not in out
    assert read_run_results(project_dir)["status"] == "not_converged"
    assert latest_audit_status(db_path) == "success"


def test_skip_convergence_check(env, monkeypatch, capsys):
    project_dir, _ = make_project(env / "skipped", with_hook=True)
    monkeypatch.setenv("DMT_PROFILES_DIR", project_dir)
    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--skip-convergence-check"]
    )
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Converged" not in out
    assert "did not converge" not in out