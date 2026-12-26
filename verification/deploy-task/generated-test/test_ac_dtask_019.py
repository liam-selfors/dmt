# hotdocs-criterion: sha256:1ee64a1d9ef16485477d9f80e52a4551144c87ba41f3809e285eeeef96f1d356
import json
import os
from pathlib import Path

import pytest

import deploy_task


HOOK_SQL = "ALTER TABLE main.customer ADD COLUMN extra INTEGER"

CUSTOMER_YAML = (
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

ORDERS_YAML = (
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def make_project(root, *, hook=False, orders=False):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    project_text = "name: shop\nconfig-version: 1\n"
    if hook:
        project_text += "on-apply-end: [" + json.dumps(HOOK_SQL) + "]\n"
    (root / "dmt_project.yml").write_text(project_text)
    db_path = str(root / "dev.duckdb")
    profiles_text = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (root / "profiles.yml").write_text(profiles_text)
    models = root / "models"
    models.mkdir(exist_ok=True)
    model_text = "version: 1\nentities:\n" + CUSTOMER_YAML
    if orders:
        model_text += ORDERS_YAML
    (models / "shop.yml").write_text(model_text)
    return str(root), db_path


def read_run_results(project_dir):
    path = Path(project_dir) / "target" / "run_results.json"
    assert path.is_file(), "run_results.json was not written"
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
            'SELECT status FROM "' + schema.replace('"', '""')
            + '".dmt_audit ORDER BY started_at DESC NULLS LAST LIMIT 1'
        ).fetchall()
        assert result, "dmt_audit has no rows"
        return result[0][0]
    finally:
        con.close()


def test_apply_converges(tmp_path, capsys):
    project_dir, _ = make_project(tmp_path / "p1")
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Converged: a fresh plan has no changes." in out
    assert read_run_results(project_dir)["status"] == "success"


def test_apply_does_not_converge(tmp_path, capsys):
    project_dir, db_path = make_project(tmp_path / "p2", hook=True)
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr().out
    assert rc == 1, out
    header = "Apply did not converge: a fresh plan still has 1 change(s):"
    assert header in out
    lines = out.splitlines()
    idx = next(i for i, line in enumerate(lines) if header in line)
    assert idx + 1 < len(lines), out
    group_line = lines[idx + 1]
    assert group_line.startswith("  [1"), group_line
    assert "extra" in group_line, group_line
    assert read_run_results(project_dir)["status"] == "not_converged"
    assert latest_audit_status(db_path) == "success"


def test_apply_skip_convergence_check(tmp_path, capsys):
    project_dir, _ = make_project(tmp_path / "p3", hook=True)
    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--skip-convergence-check"]
    )
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Converged" not in out
    assert "did not converge" not in out


def test_apply_select_converges_message(tmp_path, capsys):
    project_dir, _ = make_project(tmp_path / "p4", orders=True)
    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--select", "customer"]
    )
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Converged: a fresh plan for the selected entities has no changes." in out
    assert "Converged: a fresh plan has no changes." not in out