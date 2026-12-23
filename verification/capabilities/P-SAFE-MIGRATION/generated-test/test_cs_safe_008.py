# hotdocs-criterion: sha256:6bcd42d6b2bd1b568d628dc22eba3ca39791976880aa9319cbc79f561cfedff4
"""CS-SAFE-008: widening accepted_values applies freely; narrowing them is a
rebuild of the table, refused without --allow-destructive, and no rows are
lost either way."""

import json

import duckdb
import pytest

import deploy_task


def write_project(project_dir, values):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "ticket.yml").write_text(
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
    return db_path


def run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def rows(db_path):
    con = duckdb.connect(database=db_path)
    try:
        return sorted(
            con.execute("SELECT id, kind FROM main.ticket").fetchall()
        )
    finally:
        con.close()


def execute(db_path, sql):
    con = duckdb.connect(database=db_path)
    try:
        con.execute(sql)
    finally:
        con.close()


def test_cs_safe_008_accepted_values_widen_then_narrow(tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = write_project(project_dir, ["bug", "task"])

    code, out = run(capfd, project_dir, "apply")
    assert code == 0, out

    execute(db_path, "INSERT INTO main.ticket VALUES (1, 'bug'), (2, 'task')")
    assert rows(db_path) == [(1, "bug"), (2, "task")]

    # Widen: [bug, task] -> [bug, task, idea]
    write_project(project_dir, ["bug", "task", "idea"])
    code, out = run(capfd, project_dir, "apply")
    assert code == 0, out
    assert "Converged" in out, out
    assert rows(db_path) == [(1, "bug"), (2, "task")]

    execute(db_path, "INSERT INTO main.ticket VALUES (3, 'idea')")
    assert rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]

    # Narrow: [bug, task, idea] -> [bug, idea], a rebuild, refused
    write_project(project_dir, ["bug", "idea"])
    code, out = run(capfd, project_dir, "apply")
    assert code == 2, out
    lines = [line.lower() for line in out.splitlines()]
    assert any("rebuild" in line and "ticket" in line for line in lines), out

    assert rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]