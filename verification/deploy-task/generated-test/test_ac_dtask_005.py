# hotdocs-criterion: sha256:6cc3ff2b216907bac875e919da06cf64300f482e9a038a19de3fbe04e8f92764
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


PROJECT_YML = "name: shop\nconfig-version: 1\n"

MODEL_WITH_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(256)\n"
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
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )


def email_column_exists(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' AND lower(column_name) = 'email'"
        ).fetchall()
    finally:
        con.close()
    return len(rows) > 0


def test_destructive_column_drop_refused_then_allowed(tmp_path, capsys):
    pytest.importorskip("duckdb")
    project = tmp_path / "project"
    project.mkdir()
    db_path = str(tmp_path / "dev.duckdb")
    write(str(project / "dmt_project.yml"), PROJECT_YML)
    write(str(project / "profiles.yml"), profiles_yml(db_path))
    model_path = str(project / "models" / "customer.yml")
    write(model_path, MODEL_WITH_EMAIL)

    common = ["--project-dir", str(project), "--profiles-dir", str(project)]

    # Given: the project has been applied
    rc0 = deploy_task.main(["apply"] + common)
    out0 = capsys.readouterr()
    assert rc0 == 0, out0.out + out0.err
    assert email_column_exists(db_path)

    # The column customer.email is deleted from its model file
    write(model_path, MODEL_WITHOUT_EMAIL)

    # When: apply without --allow-destructive
    rc1 = deploy_task.main(["apply"] + common)
    out1 = capsys.readouterr()
    assert rc1 == 2, out1.out + out1.err
    assert "email" in out1.err.lower(), out1.err
    assert email_column_exists(db_path)

    # Then: apply with --allow-destructive
    rc2 = deploy_task.main(["apply"] + common + ["--allow-destructive"])
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.out + out2.err
    assert not email_column_exists(db_path)