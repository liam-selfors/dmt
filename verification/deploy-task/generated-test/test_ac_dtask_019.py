# hotdocs-criterion: sha256:6c46a4f1d54cb253ee708790dfc86c1c795269f48059dacef176638a15d06de4
import json
import os

import pytest

import deploy_task


HOOK_SQL = "ALTER TABLE main.customer ADD COLUMN extra INTEGER"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_project(base, with_hook):
    project_dir = os.path.join(str(base), "shop")
    os.makedirs(os.path.join(project_dir, "models"))
    lines = ["name: shop", "config-version: 1"]
    if with_hook:
        lines.append("on-apply-end:")
        lines.append("  - " + json.dumps(HOOK_SQL))
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("\n".join(lines) + "\n")

    db_path = os.path.join(project_dir, "shop.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)

    model = (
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
    with open(os.path.join(project_dir, "models", "customer.yml"), "w") as fh:
        fh.write(model)
    return project_dir, db_path


def read_run_results(project_dir):
    path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(path), "run_results.json not written"
    with open(path) as fh:
        return json.load(fh)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)


def test_apply_converges(tmp_path, capsys):
    project_dir, _ = make_project(tmp_path / "a", with_hook=False)
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Converged: a fresh plan has no changes." in out
    assert "did not converge" not in out
    rr = read_run_results(project_dir)
    assert rr["status"] == "success"


def test_apply_not_converged(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir, db_path = make_project(tmp_path / "b", with_hook=True)
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr().out
    assert rc == 1, out
    header = "Apply did not converge: a fresh plan still has 1 step(s):"
    assert header in out
    lines = out.splitlines()
    idx = next(i for i, line in enumerate(lines) if header in line)
    assert idx + 1 < len(lines), out
    step_line = lines[idx + 1]
    assert step_line.startswith("  [1] "), step_line
    assert "extra" in step_line
    assert "Converged: a fresh plan has no changes." not in out

    rr = read_run_results(project_dir)
    assert rr["status"] == "not_converged"

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        schemas = con.execute(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE lower(table_name) = 'dmt_audit'"
        ).fetchall()
        assert schemas, "dmt_audit table not found"
        schema = schemas[0][0]
        rows = con.execute(
            "SELECT status FROM " + schema + ".dmt_audit "
            "ORDER BY started_at DESC LIMIT 1"
        ).fetchall()
    finally:
        con.close()
    assert rows
    assert rows[0][0] == "success"


def test_apply_skip_convergence_check(tmp_path, capsys):
    project_dir, _ = make_project(tmp_path / "c", with_hook=True)
    rc = deploy_task.main(
        ["apply", "--project-dir", project_dir, "--skip-convergence-check"]
    )
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "Converged" not in out
    assert "did not converge" not in out