# hotdocs-criterion: sha256:f1dba62856e5d60fdf7dd0b3c8673ed3282bc12b47d346745d240f464b2ac969
"""CS-SAFE-002: a destructive change (dropping customer.email) is refused
without --allow-destructive (exit 2, column kept, output names the step)
and applied with it (exit 0, column gone)."""

import json
from pathlib import Path

import pytest

import deploy_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"


def _profiles_yml(project_dir):
    db_path = str(Path(project_dir).resolve() / "dev.duckdb")
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )


def _model_yml(with_email):
    lines = [
        "version: 1",
        "entities:",
        "  - name: customer",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
    ]
    if with_email:
        lines += [
            "      - name: email",
            "        type: string(320)",
        ]
    lines += [
        "      - name: full_name",
        "        type: string",
        "  - name: orders",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: customer_id",
        "        type: bigint",
        "        references: \"ref('customer')\"",
        "      - name: amount",
        "        type: \"decimal(12,2)\"",
    ]
    return "\n".join(lines) + "\n"


def _write_project(project_dir, with_email):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(PROJECT_YML)
    (project_dir / "profiles.yml").write_text(_profiles_yml(project_dir))
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(_model_yml(with_email))


def _run(verb, project_dir, *args):
    d = str(Path(project_dir).resolve())
    argv = [verb, *args, "--project-dir", d, "--profiles-dir", d]
    return deploy_task.main(argv)


def _customer_columns(project_dir):
    duckdb = pytest.importorskip("duckdb")
    db_path = str(Path(project_dir).resolve() / "dev.duckdb")
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return {r[0].lower() for r in rows}


def test_cs_safe_002_destructive_drop_column_requires_allow_destructive(tmp_path, capfd):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write_project(project_dir, with_email=True)

    # Given that applied project
    code = _run("apply", project_dir)
    capfd.readouterr()
    assert code == 0, "initial apply should succeed"
    assert "email" in _customer_columns(project_dir)

    # ... after the column customer.email is deleted from the model file
    _write_project(project_dir, with_email=False)

    # When "dmt apply" runs without --allow-destructive
    code = _run("apply", project_dir)
    captured = capfd.readouterr()
    output = (captured.out + captured.err).lower()

    # Then it exits 2, the warehouse still has customer.email,
    # and the output names the destructive step
    assert code == 2, "expected policy refusal (exit 2), got %r; output:\n%s" % (code, output)
    assert "email" in _customer_columns(project_dir)
    assert "email" in output, "output should name the destructive step:\n" + output
    assert "drop" in output, "output should name the destructive (drop) step:\n" + output

    # And when it runs with --allow-destructive, it exits 0 and the column is gone
    code = _run("apply", project_dir, "--allow-destructive")
    captured = capfd.readouterr()
    output = captured.out + captured.err
    assert code == 0, "expected exit 0 with --allow-destructive, got %r; output:\n%s" % (code, output)
    columns = _customer_columns(project_dir)
    assert "email" not in columns
    assert "id" in columns