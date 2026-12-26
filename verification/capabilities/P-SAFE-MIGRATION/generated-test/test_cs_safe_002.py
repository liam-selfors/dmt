# hotdocs-criterion: sha256:3ad62960da227d3b083f68489f57ac878d06d57d544f178b47ed5be6be9fb19e
"""CS-SAFE-002: a destructive change (dropping customer.email) is refused
without --allow-destructive (exit 2, column kept, output names the step) and
applied with it (exit 0, column gone)."""

import os

import pytest

import deploy_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _project_yml():
    return "name: shop\nconfig-version: 1\n"


def _profiles_yml(project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )


def _model_yml(with_email):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
    )
    if with_email:
        text += (
            "      - name: email\n"
            "        type: string(320)\n"
        )
    text += (
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
    )
    return text


def _run(verb, project_dir, extra, capfd):
    capfd.readouterr()
    argv = [verb] + list(extra) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + (captured.err or "")


def _customer_columns(duckdb, project_dir):
    db_path = os.path.join(project_dir, "dev.duckdb")
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT lower(column_name) FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' AND lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {r[0] for r in rows}


def test_cs_safe_002_destructive_drop_refused_then_allowed(tmp_path, capfd):
    duckdb = pytest.importorskip("duckdb")

    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir, exist_ok=True)
    _write(os.path.join(project_dir, "dmt_project.yml"), _project_yml())
    _write(os.path.join(project_dir, "profiles.yml"), _profiles_yml(project_dir))
    model_path = os.path.join(project_dir, "models", "shop.yml")
    _write(model_path, _model_yml(with_email=True))

    # Given: the applied project (CS-SAFE-001's setup).
    code, output = _run("apply", project_dir, [], capfd)
    assert code == 0, "initial apply failed:\n" + output
    cols = _customer_columns(duckdb, project_dir)
    assert "email" in cols, "precondition: customer.email should exist, got " + repr(cols)

    # ... after the column customer.email is deleted from the model file.
    _write(model_path, _model_yml(with_email=False))

    # When: dmt apply without --allow-destructive.
    code, output = _run("apply", project_dir, [], capfd)
    assert code == 2, "expected exit 2 (refused by policy), got " + repr(code) + ":\n" + output

    # The warehouse still has customer.email.
    cols = _customer_columns(duckdb, project_dir)
    assert "email" in cols, "customer.email was dropped despite refusal: " + repr(cols)

    # The output names the destructive step.
    lines = output.splitlines()
    assert any(
        "email" in line.lower() and "drop" in line.lower() for line in lines
    ), "output does not name the destructive drop of customer.email:\n" + output

    # And with --allow-destructive it exits 0 and the column is gone.
    code, output = _run("apply", project_dir, ["--allow-destructive"], capfd)
    assert code == 0, "apply --allow-destructive failed:\n" + output
    cols = _customer_columns(duckdb, project_dir)
    assert "email" not in cols, "customer.email still present: " + repr(cols)
    assert "id" in cols, "customer table lost its id column: " + repr(cols)