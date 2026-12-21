# hotdocs-criterion: sha256:8c47d01c62f4834cb269d79de0d8afe90a438052a75ed1d069bcc5e92b98697f
import os

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


PROJECT_YML = "name: shop\nconfig-version: 1\n"

MODEL_WITH_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(100)\n"
)

MODEL_WITHOUT_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: integer\n"
    "        primary_key: true\n"
)


def _profiles_yml(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n"
    )


def _email_column_exists(db_path):
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_schema) = 'main' AND lower(table_name) = 'customer'"
        ).fetchall()
    finally:
        con.close()
    names = {str(r[0]).lower() for r in rows}
    assert "id" in names, "table customer should exist with column id, got " + repr(names)
    return "email" in names


def test_ac_dtask_005_destructive_drop_column_needs_allow_destructive(tmp_path, capsys):
    project_dir = tmp_path / "project"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    db_path = tmp_path / "dev.duckdb"

    (project_dir / "dmt_project.yml").write_text(PROJECT_YML)
    (project_dir / "profiles.yml").write_text(_profiles_yml(db_path))
    model_file = models_dir / "customer.yml"
    model_file.write_text(MODEL_WITH_EMAIL)

    common = ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]

    # Given: the project has been applied.
    rc0 = deploy_task.main(["apply"] + common)
    out0 = capsys.readouterr()
    assert rc0 == 0, "initial apply failed: stdout=" + repr(out0.out) + " stderr=" + repr(out0.err)
    assert _email_column_exists(db_path)

    # ... and then the column customer.email is deleted from its model file.
    model_file.write_text(MODEL_WITHOUT_EMAIL)

    # When: apply without --allow-destructive.
    rc1 = deploy_task.main(["apply"] + common)
    out1 = capsys.readouterr()

    # Then: refused with 2, stderr names the destructive step, column still exists.
    assert rc1 == 2, "expected refusal (2): stdout=" + repr(out1.out) + " stderr=" + repr(out1.err)
    assert out1.err.strip() != ""
    assert "email" in out1.err.lower(), "stderr should name the destructive step: " + repr(out1.err)
    assert _email_column_exists(db_path), "column email must still exist after a refused apply"

    # When: apply with --allow-destructive.
    rc2 = deploy_task.main(["apply"] + common + ["--allow-destructive"])
    out2 = capsys.readouterr()

    # Then: success and the column is gone.
    assert rc2 == 0, "expected success (0): stdout=" + repr(out2.out) + " stderr=" + repr(out2.err)
    assert not _email_column_exists(db_path), "column email must be dropped"
    assert os.path.isfile(str(project_dir / "target" / "run_results.json"))