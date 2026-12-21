# hotdocs-criterion: sha256:72280bc3d3532786c3f9d9906161cfb93c634fcf6c74d281b433b9ef1367d537
"""CS-SAFE-008: widening accepted_values applies freely; narrowing them is
refused as a rebuild of the table, and no rows are lost either way."""

import os

import duckdb
import pytest

import deploy_task


def write_project(project_dir, accepted_values):
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\n" + "config-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            + "  target: dev\n"
            + "  outputs:\n"
            + "    dev:\n"
            + "      type: duckdb\n"
            + "      path: " + repr(db_path) + "\n"
            + "      schema: main\n"
        )
    models_dir = os.path.join(project_dir, "models")
    os.makedirs(models_dir, exist_ok=True)
    values = "[" + ", ".join(accepted_values) + "]"
    with open(os.path.join(models_dir, "ticket.yml"), "w") as fh:
        fh.write(
            "version: 1\n"
            + "entities:\n"
            + "  - name: ticket\n"
            + "    columns:\n"
            + "      - name: id\n"
            + "        type: bigint\n"
            + "        primary_key: true\n"
            + "      - name: kind\n"
            + "        type: string\n"
            + "        accepted_values: " + values + "\n"
        )
    return db_path


def run_dmt(capfd, project_dir, verb, *args):
    capfd.readouterr()
    code = deploy_task.main(
        [verb, *args, "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out, err = capfd.readouterr()
    return code, out + err


def execute(db_path, sql):
    con = duckdb.connect(database=db_path)
    try:
        con.execute(sql)
    finally:
        con.close()


def rows(db_path):
    con = duckdb.connect(database=db_path)
    try:
        return sorted(
            tuple(r) for r in con.execute("SELECT id, kind FROM main.ticket").fetchall()
        )
    finally:
        con.close()


def test_cs_safe_008_accepted_values_widen_then_narrow(tmp_path, capfd):
    project_dir = str(tmp_path)
    db_path = write_project(project_dir, ["bug", "task"])

    code, output = run_dmt(capfd, project_dir, "apply")
    assert code == 0, output

    execute(db_path, "INSERT INTO main.ticket VALUES (1, 'bug'), (2, 'task')")
    assert rows(db_path) == [(1, "bug"), (2, "task")]

    # Widen: [bug, task] -> [bug, task, idea]
    write_project(project_dir, ["bug", "task", "idea"])
    code, output = run_dmt(capfd, project_dir, "apply")
    assert code == 0, output
    assert "Converged" in output, output
    assert rows(db_path) == [(1, "bug"), (2, "task")]

    execute(db_path, "INSERT INTO main.ticket VALUES (3, 'idea')")
    assert rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]

    # Narrow: [bug, task, idea] -> [bug, idea]
    write_project(project_dir, ["bug", "idea"])
    code, output = run_dmt(capfd, project_dir, "apply")
    assert code == 2, output
    lowered = output.lower()
    assert any(
        "rebuild" in line and "ticket" in line for line in lowered.splitlines()
    ), output

    assert rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]