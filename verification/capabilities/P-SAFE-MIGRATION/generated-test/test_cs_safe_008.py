# hotdocs-criterion: sha256:c2bc04bea28a64d0d44d50620c0a4d89df9fbb96a9f595c3156dc7c7eaff8690
import os

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model_text(values):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: ticket\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: kind\n"
        "        type: string\n"
        "        accepted_values: [" + ", ".join(values) + "]\n"
    )


def _setup_project(project_dir):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    return db_path


def _set_values(project_dir, values):
    _write(os.path.join(project_dir, "models", "ticket.yml"), _model_text(values))


def _execute(db_path, sql, params=None):
    con = duckdb.connect(database=db_path)
    try:
        if params is None:
            con.execute(sql)
        else:
            con.execute(sql, params)
    finally:
        con.close()


def _rows(db_path):
    con = duckdb.connect(database=db_path)
    try:
        return sorted(
            (int(r[0]), r[1])
            for r in con.execute("SELECT id, kind FROM main.ticket").fetchall()
        )
    finally:
        con.close()


def test_cs_safe_008_accepted_values_widen_then_narrow(tmp_path, capfd):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = _setup_project(project_dir)

    def run(*args):
        capfd.readouterr()
        code = deploy_task.main(
            list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
        )
        captured = capfd.readouterr()
        return code, captured.out + captured.err

    # Given: applied project with ticket and two rows
    _set_values(project_dir, ["bug", "task"])
    code, out = run("apply")
    assert code == 0, out

    _execute(db_path, "INSERT INTO main.ticket VALUES (1, 'bug')")
    _execute(db_path, "INSERT INTO main.ticket VALUES (2, 'task')")
    assert _rows(db_path) == [(1, "bug"), (2, "task")]

    # When: accepted_values widen to [bug, task, idea]
    _set_values(project_dir, ["bug", "task", "idea"])
    code1, out1 = run("apply")

    # Then: first apply exits 0 with "Converged", rows kept, 'idea' insertable
    assert code1 == 0, out1
    assert "Converged" in out1, out1
    assert _rows(db_path) == [(1, "bug"), (2, "task")]
    _execute(db_path, "INSERT INTO main.ticket VALUES (3, 'idea')")
    assert _rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]

    # When: accepted_values narrow to [bug, idea]
    _set_values(project_dir, ["bug", "idea"])
    code2, out2 = run("apply")

    # Then: refused with exit 2, output names the rebuild of ticket, rows kept
    assert code2 == 2, out2
    lines = [line.lower() for line in out2.splitlines()]
    assert any("rebuild" in line and "ticket" in line for line in lines), out2
    assert _rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]