# hotdocs-criterion: sha256:8ef5e9689ac947178e39d5e0fedeb9e7f8820ba05a0c08c773a77e02536872fd
"""AC-DTASK-020: plan --preflight checks the constraints the plan would enforce
against the rows the target already holds (R-DTASK-011)."""

import re

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


ORIGINAL_MODEL = (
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
def _clean_env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "models").mkdir()
    db_path = str(project / "dev.duckdb")
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "models" / "customer.yml").write_text(ORIGINAL_MODEL)
    return project, db_path


def set_model(project, text):
    (project / "models" / "customer.yml").write_text(text)


def run_sql(db_path, statements):
    con = duckdb.connect(database=db_path)
    try:
        for sql in statements:
            con.execute(sql)
    finally:
        con.close()


def preflight_lines(out):
    return [line for line in out.splitlines() if line.startswith("Preflight: ")]


def applied_project_with_rows(tmp_path, capsys):
    project, db_path = make_project(tmp_path)
    code = deploy_task.main(["apply", "--project-dir", str(project)])
    out = capsys.readouterr()
    assert code == 0, out.out + out.err
    run_sql(
        db_path,
        [
            "INSERT INTO main.customer (id, email, name) VALUES "
            "(1, 'a@x', 'A'), (2, 'a@x', NULL), (3, 'c@x', 'C')"
        ],
    )
    set_model(project, CHANGED_MODEL)
    return project, db_path


def test_preflight_reports_violations_of_existing_rows(tmp_path, capsys):
    project, _ = applied_project_with_rows(tmp_path, capsys)

    code = deploy_task.main(["plan", "--project-dir", str(project), "--preflight"])
    captured = capsys.readouterr()
    out = captured.out

    assert code == 1, out + captured.err
    name_line = "Preflight: 1 existing row violates name on main.customer"
    assert name_line in out, out

    lines = preflight_lines(out)
    assert lines, out
    others = [
        line
        for line in lines
        if name_line not in line
        and "existing row" in line
        and "on main.customer" in line
    ]
    assert others, out
    assert re.search(r"Preflight: [0-9]+ constraint\(s\) checked, 2 violated", lines[-1]), lines[-1]


def test_preflight_passes_after_violating_row_deleted(tmp_path, capsys):
    project, db_path = applied_project_with_rows(tmp_path, capsys)
    run_sql(db_path, ["DELETE FROM main.customer WHERE id = 2"])

    code = deploy_task.main(["plan", "--project-dir", str(project), "--preflight"])
    captured = capsys.readouterr()
    out = captured.out

    assert code == 0, out + captured.err
    lines = preflight_lines(out)
    assert lines, out
    assert lines[-1].endswith(", 0 violated"), lines[-1]


def test_preflight_checks_nothing_when_table_does_not_exist(tmp_path, capsys):
    project, _ = make_project(tmp_path)
    set_model(project, CHANGED_MODEL)

    code = deploy_task.main(["plan", "--project-dir", str(project), "--preflight"])
    captured = capsys.readouterr()
    out = captured.out

    assert code == 0, out + captured.err
    assert "Preflight: 0 constraint(s) checked, 0 violated" in out, out