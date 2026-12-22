# hotdocs-criterion: sha256:a3a963254942d2a4fff7e146993748f523d30409d2f2574580664f302096559f
"""CS-SAFE-008: widening accepted_values applies safely; narrowing them is a
rebuild that is refused without --allow-destructive, keeping every row."""

import duckdb

import deploy_task


def write_project(project_dir, accepted_values):
    (project_dir / "models").mkdir(exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    values = "[" + ", ".join(repr(v) for v in accepted_values) + "]"
    (project_dir / "models" / "ticket.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: ticket\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: kind\n"
        "        type: string\n"
        "        accepted_values: " + values + "\n"
    )
    return db_path


def run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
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
        return [tuple(r) for r in con.execute(
            "SELECT id, kind FROM main.ticket ORDER BY id").fetchall()]
    finally:
        con.close()


def test_cs_safe_008_accepted_values_widen_then_narrow(tmp_path, capfd):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()

    db_path = write_project(project_dir, ["bug", "task"])
    code, output = run(["apply"], project_dir, capfd)
    assert code == 0, output

    execute(db_path, "INSERT INTO main.ticket VALUES (1, 'bug')")
    execute(db_path, "INSERT INTO main.ticket VALUES (2, 'task')")

    # Widen: [bug, task] -> [bug, task, idea]
    write_project(project_dir, ["bug", "task", "idea"])
    code, output = run(["apply"], project_dir, capfd)
    assert code == 0, output
    assert "Converged" in output, output
    assert rows(db_path) == [(1, "bug"), (2, "task")]
    execute(db_path, "INSERT INTO main.ticket VALUES (3, 'idea')")
    assert rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]

    # Narrow: [bug, task, idea] -> [bug, idea]
    write_project(project_dir, ["bug", "idea"])
    code, output = run(["apply"], project_dir, capfd)
    assert code == 2, output
    assert "rebuild" in output.lower(), output
    assert "ticket" in output, output
    assert rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]