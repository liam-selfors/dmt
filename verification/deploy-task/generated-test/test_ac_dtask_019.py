# hotdocs-criterion: sha256:08a98055211782410e82fe79819f5ea54f7be99e90921cc0f60a4e5d03208d8c
import json
import os

import pytest

import deploy_task


HOOK_SQL = "ALTER TABLE main.customer ADD COLUMN extra INTEGER"


def make_project(root, with_hook):
    root.mkdir(parents=True, exist_ok=True)
    project_yml = "name: shop\nconfig-version: 1\n"
    if with_hook:
        project_yml += "on-apply-end:\n  - " + json.dumps(HOOK_SQL) + "\n"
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
    models.mkdir()
    (models / "customer.yml").write_text(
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
    return root, db_path


def read_run_results(root):
    path = root / "target" / "run_results.json"
    assert path.is_file(), "run_results.json was not written"
    with open(path) as fh:
        return json.load(fh)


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
            "ORDER BY started_at DESC NULLS LAST LIMIT 1"
        ).fetchall()
        assert result, "dmt_audit has no rows"
        return result[0][0]
    finally:
        con.close()


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def test_apply_converges(tmp_path, capsys):
    root, _ = make_project(tmp_path / "converge", with_hook=False)
    rc = deploy_task.main(["apply", "--project-dir", str(root)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Converged: a fresh plan has no changes." in out
    assert read_run_results(root)["status"] == "success"


def test_apply_not_converged(tmp_path, capsys):
    root, db_path = make_project(tmp_path / "drift", with_hook=True)
    rc = deploy_task.main(["apply", "--project-dir", str(root)])
    out = capsys.readouterr().out
    assert rc == 1, out
    header = "Apply did not converge: a fresh plan still has 1 change(s):"
    assert header in out
    lines = out.splitlines()
    idx = next(i for i, line in enumerate(lines) if header in line)
    assert idx + 1 < len(lines), out
    nxt = lines[idx + 1]
    assert nxt.startswith("  [1] "), nxt
    assert "extra" in nxt, nxt
    assert read_run_results(root)["status"] == "not_converged"
    assert latest_audit_status(db_path) == "success"


def test_apply_skip_convergence_check(tmp_path, capsys):
    root, _ = make_project(tmp_path / "skip", with_hook=True)
    rc = deploy_task.main(
        ["apply", "--project-dir", str(root), "--skip-convergence-check"]
    )
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Converged" not in out
    assert "did not converge" not in out