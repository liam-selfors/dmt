# hotdocs-criterion: sha256:c06c93c00cf06a572daff3be0fd31d878bde6ad8f8f2f7ca65fd10845d367942
"""AC-DTASK-005: dmt apply refuses a destructive plan without
--allow-destructive (exit 2, stderr names the step, column kept), and
applies it with the flag (exit 0, column gone)."""

import os

import duckdb
import pytest

import deploy_task


MODEL_WITH_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
)

MODEL_WITHOUT_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
        "        primary_key: true\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _columns(db_path):
    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project_dir = str(tmp_path / "shop")
    db_path = str(tmp_path / "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    model_path = os.path.join(project_dir, "models", "customer.yml")
    _write(model_path, MODEL_WITH_EMAIL)
    return project_dir, db_path, model_path


def _argv(project_dir, *extra):
    return [
        "apply",
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--target", "dev",
    ] + list(extra)


def test_destructive_apply_refused_then_allowed(project, capsys):
    project_dir, db_path, model_path = project

    # Given: an applied project.
    rc0 = deploy_task.main(_argv(project_dir))
    out0 = capsys.readouterr()
    assert rc0 == 0, "initial apply failed: " + out0.out + out0.err
    assert "email" in _columns(db_path)

    # ... after the column customer.email is deleted from its model file.
    _write(model_path, MODEL_WITHOUT_EMAIL)

    # When: apply without --allow-destructive.
    rc1 = deploy_task.main(_argv(project_dir))
    out1 = capsys.readouterr()

    # Then: refused with 2, stderr names the destructive step, column kept.
    assert rc1 == 2, "stdout: " + out1.out + "\nstderr: " + out1.err
    assert "error: " in out1.err
    assert "email" in out1.err.lower()
    assert "email" in _columns(db_path)

    # When: apply with --allow-destructive.
    rc2 = deploy_task.main(_argv(project_dir, "--allow-destructive"))
    out2 = capsys.readouterr()

    # Then: returns 0 and the column is gone.
    assert rc2 == 0, "stdout: " + out2.out + "\nstderr: " + out2.err
    cols = _columns(db_path)
    assert "customer_id" in cols
    assert "email" not in cols