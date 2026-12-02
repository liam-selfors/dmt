# hotdocs-criterion: sha256:76a442d182549dcf4248ae965698bd487cc1b70cd5725acc1b8928acea164eac
import os
import re

import pytest

import deploy_task


BASE_MODEL = (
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

CHANGED_MODEL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "        unique: true\n"
    "      - name: name\n"
    "        type: string\n"
    "        nullable: false\n"
)


@pytest.fixture(autouse=True)
def _isolated_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def make_project(root, model_text):
    project = root / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(root / "shop.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    write_model(project, model_text)
    return project, db_path


def write_model(project, model_text):
    (project / "models" / "shop.yml").write_text(model_text, encoding="utf-8")


def preflight_lines(out):
    return [line.strip() for line in out.splitlines() if line.strip().startswith("Preflight: ")]


def run_plan_preflight(project, capsys):
    capsys.readouterr()
    rc = deploy_task.main(["plan", "--project-dir", str(project), "--preflight"])
    out = capsys.readouterr().out
    return rc, out


def test_preflight_counts_existing_violations(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project, db_path = make_project(tmp_path / "applied", BASE_MODEL)

    rc = deploy_task.main(["apply", "--project-dir", str(project)])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err

    con = duckdb.connect(db_path)
    try:
        con.execute(
            "INSERT INTO main.customer (id, email, name) VALUES "
            "(1, 'a@x', 'A'), (2, 'a@x', NULL), (3, 'c@x', 'C')"
        )
    finally:
        con.close()

    write_model(project, CHANGED_MODEL)

    # Scenario 1: violations exist
    rc, out = run_plan_preflight(project, capsys)
    assert rc == 1, out
    assert "Preflight: 1 existing rows violate name on main.customer" in out, out
    lines = preflight_lines(out)
    assert lines, out
    others = [
        line
        for line in lines
        if "existing rows violate" in line
        and "on main.customer" in line
        and not line.startswith("Preflight: 1 existing rows violate name on main.customer")
    ]
    assert len(others) >= 1, out
    assert re.fullmatch(r"Preflight: [0-9]+ constraint\(s\) checked, 2 violated", lines[-1]), out

    # Scenario 2: delete the offending row
    con = duckdb.connect(db_path)
    try:
        con.execute("DELETE FROM main.customer WHERE id = 2")
    finally:
        con.close()

    rc, out = run_plan_preflight(project, capsys)
    assert rc == 0, out
    lines = preflight_lines(out)
    assert lines, out
    assert lines[-1].endswith(", 0 violated"), out


def test_preflight_on_unapplied_project_checks_nothing(tmp_path, capsys):
    pytest.importorskip("duckdb")
    project, _db_path = make_project(tmp_path / "fresh", CHANGED_MODEL)

    rc, out = run_plan_preflight(project, capsys)
    assert rc == 0, out
    assert "Preflight: 0 constraint(s) checked, 0 violated" in out, out