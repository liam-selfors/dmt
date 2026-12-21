# hotdocs-criterion: sha256:d03f3cd9bf86af8bfc7cf6ad0559dbbbb7b4003297e31e677e2be5fbf2d81d65
"""AC-DTASK-005: dmt apply refuses a destructive plan without --allow-destructive
(exit 2, the destructive step named on stderr, the column kept) and applies it
with --allow-destructive (exit 0, the column gone)."""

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
    "      - name: customer_id\n"
    "        type: integer\n"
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
    "        type: integer\n"
    "        primary_key: true\n"
)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def profiles_yml(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + repr(db_path) + "\n"
    )


def email_column_exists(db_path):
    con = duckdb.connect(database=db_path, read_only=False)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' AND lower(column_name) = 'email'"
        ).fetchall()
    finally:
        con.close()
    return len(rows) > 0


def customer_table_exists(db_path):
    con = duckdb.connect(database=db_path, read_only=False)
    try:
        rows = con.execute(
            "SELECT table_name FROM information_schema.tables "
            "WHERE lower(table_name) = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return len(rows) > 0


def test_apply_refuses_destructive_then_applies_with_allow_destructive(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = str(tmp_path / "shop")
    db_path = str(tmp_path / "dev.duckdb")
    write(os.path.join(project_dir, "dmt_project.yml"), PROJECT_YML)
    write(os.path.join(project_dir, "profiles.yml"), profiles_yml(db_path))
    model_path = os.path.join(project_dir, "models", "customer.yml")
    write(model_path, MODEL_WITH_EMAIL)

    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given: the project is applied.
    rc0 = deploy_task.main(["apply"] + common)
    captured = capsys.readouterr()
    assert rc0 == 0, captured.out + captured.err
    assert customer_table_exists(db_path)
    assert email_column_exists(db_path)

    # ... then the column customer.email is deleted from its model file.
    write(model_path, MODEL_WITHOUT_EMAIL)

    # When: apply without --allow-destructive.
    rc1 = deploy_task.main(["apply"] + common)
    first = capsys.readouterr()

    # Then: refused with 2, stderr names the destructive step, column kept.
    assert rc1 == 2, first.out + first.err
    assert "email" in first.err.lower(), first.err
    assert email_column_exists(db_path)

    # When: apply with --allow-destructive.
    rc2 = deploy_task.main(["apply"] + common + ["--allow-destructive"])
    second = capsys.readouterr()

    # Then: returns 0 and the column is gone.
    assert rc2 == 0, second.out + second.err
    assert customer_table_exists(db_path)
    assert not email_column_exists(db_path)