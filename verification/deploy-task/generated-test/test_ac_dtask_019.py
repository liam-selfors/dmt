# hotdocs-criterion: sha256:e2ca3267ab1993b6346ddd7784bc06125d6db43791a563ef1a5fad0d48d3765c
"""AC-DTASK-019: dmt apply confirms convergence by re-planning after a successful apply.

Covers R-DTASK-010.
"""
import json
import os

import pytest

import deploy_task


HOOK_SQL = "ALTER TABLE main.customer ADD COLUMN extra INTEGER"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(base, with_hook):
    project_dir = str(base)
    os.makedirs(project_dir, exist_ok=True)

    project_yml = "name: shop\n" + "config-version: 1\n"
    if with_hook:
        project_yml = project_yml + "on-apply-end:\n" + "  - " + repr(HOOK_SQL) + "\n"
    _write(os.path.join(project_dir, "dmt_project.yml"), project_yml)

    db_path = os.path.join(project_dir, "dev.duckdb")
    profiles_yml = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n"
    )
    _write(os.path.join(project_dir, "profiles.yml"), profiles_yml)

    model_yml = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string\n"
        + "      - name: name\n"
        + "        type: string\n"
    )
    _write(os.path.join(project_dir, "models", "customer.yml"), model_yml)
    return project_dir, db_path


def _read_run_results(project_dir):
    path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(path), "run_results.json was not written at " + path
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _latest_audit_status(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        schemas = con.execute(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE lower(table_name) = 'dmt_audit'"
        ).fetchall()
        assert schemas, "dmt_audit table not found in the target database"
        schema = schemas[0][0]
        rows = con.execute(
            'SELECT status FROM "' + schema + '".dmt_audit '
            "ORDER BY started_at DESC NULLS LAST, finished_at DESC NULLS LAST LIMIT 1"
        ).fetchall()
        assert rows, "dmt_audit has no rows"
        return rows[0][0]
    finally:
        con.close()


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    pytest.importorskip("duckdb")


def test_apply_converges(tmp_path, monkeypatch, capsys):
    project_dir, _ = _make_project(tmp_path / "converged", with_hook=False)
    monkeypatch.chdir(project_dir)

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr().out

    assert rc == 0, out
    assert "Converged: a fresh plan has no changes." in out
    rr = _read_run_results(project_dir)
    assert rr["status"] == "success"


def test_apply_not_converged(tmp_path, monkeypatch, capsys):
    project_dir, db_path = _make_project(tmp_path / "not_converged", with_hook=True)
    monkeypatch.chdir(project_dir)

    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr().out

    assert rc == 1, out
    header = "Apply did not converge: a fresh plan still has 1 change(s):"
    assert header in out, out
    lines = out.splitlines()
    idx = next(i for i, line in enumerate(lines) if header in line)
    assert idx + 1 < len(lines), out
    next_line = lines[idx + 1]
    assert next_line.startswith("  [1] "), next_line
    assert "extra" in next_line, next_line
    assert "Converged: a fresh plan has no changes." not in out

    rr = _read_run_results(project_dir)
    assert rr["status"] == "not_converged"

    assert _latest_audit_status(db_path) == "success"


def test_apply_skip_convergence_check(tmp_path, monkeypatch, capsys):
    project_dir, _ = _make_project(tmp_path / "skipped", with_hook=True)
    monkeypatch.chdir(project_dir)

    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--skip-convergence-check"]
    )
    out = capsys.readouterr().out

    assert rc == 0, out
    assert "Converged" not in out
    assert "did not converge" not in out