# hotdocs-criterion: sha256:7dda6a3acc59019cab6d1e4176d653a1841705dfc0f3c3a3ef6c55d7e2a7141e
"""CS-SAFE-002: a dropped column is refused without --allow-destructive and
applied with it."""

import json

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


MODEL_WITH_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string(320)\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
)

MODEL_WITHOUT_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
)


def write_project(project_dir):
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_WITH_EMAIL)
    return db_path


def run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def customer_has_email(db_path):
    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_name) = 'customer' "
            "AND lower(table_schema) = 'main'"
        ).fetchall()
    finally:
        con.close()
    names = {str(r[0]).lower() for r in rows}
    assert "id" in names, "customer table missing: " + repr(names)
    return "email" in names


def test_cs_safe_002_drop_column_requires_allow_destructive(tmp_path, capfd):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    db_path = write_project(project_dir)

    # Given: the applied project.
    code, out = run(capfd, project_dir, "apply")
    assert code == 0, "initial apply failed:\n" + out
    assert customer_has_email(db_path)

    # ... after customer.email is deleted from the model file.
    (project_dir / "models" / "shop.yml").write_text(MODEL_WITHOUT_EMAIL)

    # When: apply without --allow-destructive.
    code, out = run(capfd, project_dir, "apply")

    # Then: exit 2, column still there, output names the destructive step.
    assert code == 2, "expected exit 2, got " + repr(code) + ":\n" + out
    assert customer_has_email(db_path), "email was dropped despite refusal"
    lines = out.lower().splitlines()
    assert any("email" in line and "drop" in line for line in lines), (
        "output does not name the destructive drop of email:\n" + out
    )

    # And: with --allow-destructive, exit 0 and the column is gone.
    code, out = run(capfd, project_dir, "apply", "--allow-destructive")
    assert code == 0, "destructive apply failed:\n" + out
    assert not customer_has_email(db_path), "email column still present"