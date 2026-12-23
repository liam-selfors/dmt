# hotdocs-criterion: sha256:f062982b3eee4c6d8fcd25a87ac05379aa1f8750607977ba94d2a1d30c04525e
"""AC-DTASK-005: a destructive plan is refused without --allow-destructive
and applied with it."""

import pytest

import deploy_task


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def model_text(with_email):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
    )
    if with_email:
        text = text + (
            "      - name: email\n"
            "        type: string\n"
        )
    return text


def column_names(duckdb, db_path):
    con = duckdb.connect(database=str(db_path))
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


def test_destructive_change_refused_then_allowed(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project = tmp_path / "project"
    project.mkdir()
    db_path = tmp_path / "dev.duckdb"

    write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    write(
        project / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n",
    )
    model_file = project / "models" / "customer.yml"
    write(model_file, model_text(True))

    base_args = ["--project-dir", str(project), "--profiles-dir", str(project)]

    # Given: the project is applied.
    rc = deploy_task.main(["apply"] + base_args)
    captured = capsys.readouterr()
    assert rc == 0, captured.err
    assert "email" in column_names(duckdb, db_path)

    # ... and customer.email is then deleted from the model file.
    write(model_file, model_text(False))

    # When: apply without --allow-destructive.
    rc = deploy_task.main(["apply"] + base_args)
    captured = capsys.readouterr()

    # Then: refused with 2, stderr names the destructive step, column remains.
    assert rc == 2, captured.out + captured.err
    assert "email" in captured.err.lower(), captured.err
    assert "email" in column_names(duckdb, db_path)

    # When: apply with --allow-destructive.
    rc = deploy_task.main(["apply"] + base_args + ["--allow-destructive"])
    captured = capsys.readouterr()

    # Then: returns 0 and the column is gone.
    assert rc == 0, captured.out + captured.err
    cols = column_names(duckdb, db_path)
    assert "customer_id" in cols
    assert "email" not in cols