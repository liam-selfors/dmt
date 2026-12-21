# hotdocs-criterion: sha256:fd6e470777eaefad30b9373249db1ba09f639dcfcefbf55095c0d4747aaa1f31
"""CS-SAFE-002: a destructive change (dropping customer.email) is refused
without --allow-destructive (exit 2, column kept, output names the step)
and applied with it (exit 0, column gone)."""

import json

import pytest

import catalog_introspector  # noqa: F401
import conformance_task  # noqa: F401
import connectors  # noqa: F401
import dependency_graph  # noqa: F401
import deploy_executor  # noqa: F401
import deploy_task
import dialect_bigquery  # noqa: F401
import dialect_databricks  # noqa: F401
import dialect_duckdb  # noqa: F401
import dialect_oracle  # noqa: F401
import dialect_postgres  # noqa: F401
import dialect_redshift  # noqa: F401
import dialect_snowflake  # noqa: F401
import dialect_tsql  # noqa: F401
import diff_engine  # noqa: F401
import migration_planner  # noqa: F401
import type_system  # noqa: F401


def _model_text(with_email):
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


def _write_project(project_dir, with_email=True):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n"
    )
    db_path = str(project_dir / "dev.duckdb")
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
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(_model_text(with_email))
    return db_path


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _customer_columns(db_path):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


def test_cs_safe_002_destructive_drop_column_requires_allow_destructive(tmp_path, capfd):
    pytest.importorskip("duckdb")
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    db_path = _write_project(project_dir, with_email=True)

    code, out = _run(capfd, project_dir, "apply")
    assert code == 0, out
    assert "email" in _customer_columns(db_path)

    # Delete customer.email from the model file.
    (project_dir / "models" / "shop.yml").write_text(_model_text(False))

    code, out = _run(capfd, project_dir, "apply")
    assert code == 2, out
    cols = _customer_columns(db_path)
    assert "email" in cols, cols
    lowered = out.lower()
    assert "email" in lowered, out
    assert "drop" in lowered, out

    code, out = _run(capfd, project_dir, "apply", "--allow-destructive")
    assert code == 0, out
    cols = _customer_columns(db_path)
    assert "email" not in cols, cols
    assert "id" in cols, cols