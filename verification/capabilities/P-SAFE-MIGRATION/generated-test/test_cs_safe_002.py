# hotdocs-criterion: sha256:057c400b8a51f9fba4b3894a4f030136731f020242bb3768d6d8972c407ed0aa
"""CS-SAFE-002: a destructive change (dropping customer.email) is refused
without --allow-destructive and applied with it."""

import duckdb

import catalog_introspector
import conformance_task
import connectors
import dependency_graph
import deploy_executor
import deploy_task
import dialect_bigquery
import dialect_databricks
import dialect_duckdb
import dialect_oracle
import dialect_postgres
import dialect_redshift
import dialect_snowflake
import dialect_tsql
import diff_engine
import migration_planner
import type_system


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
    "      - name: full_name\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)

MODEL_WITHOUT_EMAIL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: full_name\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(MODEL_WITH_EMAIL)
    return db_path


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


def _customer_columns(db_path):
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return {r[0].lower() for r in rows}


def test_cs_safe_002_drop_column_requires_allow_destructive(tmp_path, capfd):
    project_dir = tmp_path / "project"
    db_path = _write_project(project_dir)

    # Given an applied project
    code, output = _run(capfd, project_dir, "apply")
    assert code == 0, output
    cols = _customer_columns(db_path)
    assert "email" in cols, cols

    # ... after the column customer.email is deleted from the model file
    (project_dir / "models" / "shop.yml").write_text(MODEL_WITHOUT_EMAIL)

    # When "dmt apply" runs without --allow-destructive
    code, output = _run(capfd, project_dir, "apply")

    # Then it exits 2, the warehouse still has customer.email, and the
    # output names the destructive step
    assert code == 2, output
    cols = _customer_columns(db_path)
    assert "email" in cols, cols
    lowered = output.lower()
    assert "email" in lowered, output
    assert "drop" in lowered, output

    # And when it runs with --allow-destructive, it exits 0 and the column
    # is gone
    code, output = _run(capfd, project_dir, "apply", "--allow-destructive")
    assert code == 0, output
    cols = _customer_columns(db_path)
    assert "email" not in cols, cols
    assert "id" in cols, cols