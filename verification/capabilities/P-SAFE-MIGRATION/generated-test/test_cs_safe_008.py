# hotdocs-criterion: sha256:c7093bf768be469fc6856aaa50521fa2a665575394f252ef0a992636199a6e4c
"""CS-SAFE-008: widening accepted_values applies freely; narrowing them is a
rebuild of the table and is refused without --allow-destructive."""

import os

import pytest

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import deploy_task

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_project(project_dir, values):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "ticket.yml"), "w") as f:
        f.write(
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


def run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


def execute(db_path, sql):
    con = duckdb.connect(db_path)
    try:
        con.execute(sql)
    finally:
        con.close()


def rows(db_path):
    con = duckdb.connect(db_path)
    try:
        return sorted(
            tuple(r) for r in con.execute("SELECT id, kind FROM main.ticket").fetchall()
        )
    finally:
        con.close()


def test_cs_safe_008(tmp_path, capfd):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)

    db_path = write_project(project_dir, ["bug", "task"])
    code, output = run(capfd, project_dir, "apply")
    assert code == 0, output

    execute(db_path, "INSERT INTO main.ticket VALUES (1, 'bug'), (2, 'task')")
    assert rows(db_path) == [(1, "bug"), (2, "task")]

    # Widen accepted_values: applies without --allow-destructive.
    write_project(project_dir, ["bug", "task", "idea"])
    code, output = run(capfd, project_dir, "apply")
    assert code == 0, output
    assert "Converged" in output, output
    assert rows(db_path) == [(1, "bug"), (2, "task")]
    execute(db_path, "INSERT INTO main.ticket VALUES (3, 'idea')")
    assert rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]

    # Narrow accepted_values: a rebuild of ticket, refused.
    write_project(project_dir, ["bug", "idea"])
    code, output = run(capfd, project_dir, "apply")
    assert code == 2, output
    assert any(
        "rebuild" in line.lower() and "ticket" in line
        for line in output.splitlines()
    ), output
    assert rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]