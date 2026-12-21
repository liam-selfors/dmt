# hotdocs-criterion: sha256:ed5687f51eaa8b37bd3b8b1534b913f5c2212381c4642fce60cadb293178c619
"""CS-SAFE-002: dropping a column is refused without --allow-destructive.

Given an applied project (entities customer and orders on a duckdb target),
after the column customer.email is deleted from the model file, "dmt apply"
without --allow-destructive exits 2, leaves customer.email in the warehouse
and names the destructive step in its output; with --allow-destructive it
exits 0 and the column is gone.
"""

import json
from pathlib import Path

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def write_project(project_dir: Path) -> Path:
    db_path = project_dir / "dev.duckdb"
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(str(db_path)) + "\n"
        + "      schema: main\n"
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_WITH_EMAIL)
    return db_path


def run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def customer_columns(db_path: Path):
    con = duckdb.connect(database=str(db_path), read_only=True)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]).lower() for r in rows}


def test_cs_safe_002_drop_column_requires_allow_destructive(tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = write_project(project_dir)

    # Given: the project is applied.
    code, out = run(["apply"], project_dir, capfd)
    assert code == 0, out
    cols = customer_columns(db_path)
    assert "id" in cols and "email" in cols, cols

    # ...and customer.email is then deleted from the model file.
    (project_dir / "models" / "shop.yml").write_text(MODEL_WITHOUT_EMAIL)

    # When: apply runs without --allow-destructive.
    code, out = run(["apply"], project_dir, capfd)

    # Then: refused by policy, column kept, destructive step named.
    assert code == 2, out
    assert "email" in customer_columns(db_path)
    step_lines = [
        line for line in out.splitlines()
        if "email" in line.lower() and "drop" in line.lower()
    ]
    assert step_lines, (
        "output does not name the destructive drop of customer.email:\n" + out
    )

    # And: with --allow-destructive it exits 0 and the column is gone.
    code, out = run(["apply", "--allow-destructive"], project_dir, capfd)
    assert code == 0, out
    cols = customer_columns(db_path)
    assert "email" not in cols, cols
    assert "id" in cols, cols