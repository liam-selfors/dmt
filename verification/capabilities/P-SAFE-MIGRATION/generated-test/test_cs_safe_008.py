# hotdocs-criterion: sha256:db2ee3bdd24cd491a483afa70ea92d448023559158fd6fde4e3af97013f6bd4b
"""CS-SAFE-008: widening accepted_values applies freely; narrowing them is a
rebuild that is refused without --allow-destructive, and no rows are lost."""

import os

import duckdb
import pytest

import deploy_task


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model(values):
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


def _setup_project(root):
    project = os.path.join(str(root), "project")
    os.makedirs(os.path.join(project, "models"))
    _write(
        os.path.join(project, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project, "dev.duckdb")
    _write(
        os.path.join(project, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    return project, db_path


def _set_values(project, values):
    _write(os.path.join(project, "models", "ticket.yml"), _model(values))


def _run(capfd, project, *args):
    capfd.readouterr()
    code = deploy_task.main(
        ["apply"] + list(args) + ["--project-dir", project, "--profiles-dir", project]
    )
    out, err = capfd.readouterr()
    return code, out + err


def _rows(db_path):
    con = duckdb.connect(db_path)
    try:
        return [tuple(r) for r in con.execute(
            "SELECT id, kind FROM main.ticket ORDER BY id"
        ).fetchall()]
    finally:
        con.close()


def _execute(db_path, sql):
    con = duckdb.connect(db_path)
    try:
        con.execute(sql)
    finally:
        con.close()


def test_cs_safe_008_accepted_values_widen_then_narrow(tmp_path, capfd):
    project, db_path = _setup_project(tmp_path)

    # Given: ticket applied, two rows inserted.
    _set_values(project, ["bug", "task"])
    code, output = _run(capfd, project)
    assert code == 0, output

    _execute(db_path, "INSERT INTO main.ticket VALUES (1, 'bug'), (2, 'task')")
    assert _rows(db_path) == [(1, "bug"), (2, "task")]

    # When: accepted_values widen to [bug, task, idea] and apply runs.
    _set_values(project, ["bug", "task", "idea"])
    code, output = _run(capfd, project)

    # Then: exits 0, converged, rows kept, (3, 'idea') insertable.
    assert code == 0, output
    assert "Converged" in output, output
    assert _rows(db_path) == [(1, "bug"), (2, "task")]
    _execute(db_path, "INSERT INTO main.ticket VALUES (3, 'idea')")
    assert _rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]

    # When: accepted_values narrow to [bug, idea] and apply runs again.
    _set_values(project, ["bug", "idea"])
    code, output = _run(capfd, project)

    # Then: refused by policy, output names the rebuild of ticket, rows kept.
    assert code == 2, output
    assert any(
        "rebuild" in line.lower() and "ticket" in line
        for line in output.splitlines()
    ), output
    assert _rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]