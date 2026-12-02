# hotdocs-criterion: sha256:43f708260a0c6353686e821985a410d4d26faf1bd1f4d76194299de79ddea8f1
"""AC-DTASK-005: a destructive plan is refused without --allow-destructive
and applied with it."""

import os

import pytest

import deploy_task


duckdb = pytest.importorskip("duckdb")


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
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
    "        type: string\n"
    "      - name: full_name\n"
    "        type: string\n"
)

MODEL_WITHOUT_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: full_name\n"
    "        type: string\n"
)


def _columns(db_path):
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' AND lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project_dir = str(tmp_path / "proj")
    db_path = str(tmp_path / "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\nprofile: shop\n",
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


def test_destructive_apply_refused_then_allowed(project, capsys):
    project_dir, db_path, model_path = project
    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given: the project has been applied.
    rc = deploy_task.main(["apply"] + common)
    out, err = capsys.readouterr()
    assert rc == 0, "initial apply failed: stdout=" + out + " stderr=" + err
    assert "email" in _columns(db_path)

    # ... and then the column customer.email is deleted from the model file.
    _write(model_path, MODEL_WITHOUT_EMAIL)

    # When: apply without --allow-destructive.
    rc = deploy_task.main(["apply"] + common)
    out, err = capsys.readouterr()

    # Then: refused with 2, stderr names the destructive step, column remains.
    assert rc == 2, "stdout=" + out + " stderr=" + err
    assert err.strip() != ""
    assert "customer" in err.lower()
    assert "email" in _columns(db_path)

    # When: apply with --allow-destructive.
    rc = deploy_task.main(["apply"] + common + ["--allow-destructive"])
    out, err = capsys.readouterr()

    # Then: succeeds and the column is gone.
    assert rc == 0, "stdout=" + out + " stderr=" + err
    cols = _columns(db_path)
    assert "email" not in cols
    assert "customer_id" in cols
    assert "full_name" in cols