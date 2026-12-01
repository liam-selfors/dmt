# hotdocs-criterion: sha256:744066c262fc5d7fabe8811a63f5de8ecd77701ba6c56bb464779cdbab9a4785
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


MODEL_WITH_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(200)\n"
)

MODEL_WITHOUT_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
)


def _email_column_exists(duckdb, db_path):
    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' AND lower(column_name) = 'email'"
        ).fetchall()
    finally:
        con.close()
    return len(rows) > 0


def _customer_exists(duckdb, db_path):
    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE lower(table_name) = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return len(rows) > 0


def test_ac_dtask_005_destructive_apply_refused_then_allowed(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project = tmp_path / "proj"
    project.mkdir()
    models = project / "models"
    models.mkdir()
    db_path = str(project / "dev.duckdb")

    _write(
        str(project / "dmt_project.yml"),
        "name: shop\n" "config-version: 1\n" "profile: shop\n",
    )
    _write(
        str(project / "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(db_path) + "\n",
    )
    model_file = str(models / "customer.yml")
    _write(model_file, MODEL_WITH_EMAIL)

    project_dir = str(project)
    base_argv = ["apply", "--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given: the project has been applied.
    rc0 = deploy_task.main(list(base_argv))
    out0 = capsys.readouterr()
    assert rc0 == 0, "initial apply failed: stdout=" + out0.out + " stderr=" + out0.err
    assert _customer_exists(duckdb, db_path)
    assert _email_column_exists(duckdb, db_path)

    # ... after the column customer.email is deleted from its model file.
    _write(model_file, MODEL_WITHOUT_EMAIL)

    # When: apply without --allow-destructive.
    rc1 = deploy_task.main(list(base_argv))
    out1 = capsys.readouterr()

    # Then: returns 2, stderr names the destructive step, column still exists.
    assert rc1 == 2, "stdout=" + out1.out + " stderr=" + out1.err
    assert "email" in out1.err.lower(), "stderr does not name the destructive step: " + out1.err
    assert _email_column_exists(duckdb, db_path)

    # When: apply with --allow-destructive.
    rc2 = deploy_task.main(list(base_argv) + ["--allow-destructive"])
    out2 = capsys.readouterr()

    # Then: returns 0 and the column is gone.
    assert rc2 == 0, "stdout=" + out2.out + " stderr=" + out2.err
    assert not _email_column_exists(duckdb, db_path)
    assert _customer_exists(duckdb, db_path)
    assert os.path.isfile(os.path.join(project_dir, "target", "run_results.json"))