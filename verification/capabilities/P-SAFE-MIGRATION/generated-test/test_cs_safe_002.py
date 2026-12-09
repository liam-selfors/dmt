# hotdocs-criterion: sha256:fe389cf40f9824a402fbc2f85dd51d1aaa651cc6609b6001a971b5ba5db06bf7
"""CS-SAFE-002: a destructive change (dropping customer.email) is refused
without --allow-destructive and applied with it."""

import json
from pathlib import Path

import duckdb

import deploy_task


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
    "        references: \"ref('customer')\"\n"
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
    "        references: \"ref('customer')\"\n"
    "      - name: amount\n"
    "        type: \"decimal(12,2)\"\n"
)


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(MODEL_WITH_EMAIL, encoding="utf-8")
    return db_path


def _run(verb_args, project_dir, capfd):
    capfd.readouterr()
    argv = list(verb_args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _customer_columns(db_path):
    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT lower(column_name) FROM information_schema.columns "
            "WHERE lower(table_schema) = 'main' AND lower(table_name) = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return {r[0] for r in rows}


def test_cs_safe_002_drop_column_requires_allow_destructive(tmp_path, capfd):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    db_path = _write_project(project_dir)

    # Given: the applied project
    code, out = _run(["apply"], project_dir, capfd)
    assert code == 0, out
    assert "email" in _customer_columns(db_path)

    # ... after customer.email is deleted from the model file
    (project_dir / "models" / "shop.yml").write_text(
        MODEL_WITHOUT_EMAIL, encoding="utf-8"
    )

    # When: apply without --allow-destructive
    code, out = _run(["apply"], project_dir, capfd)

    # Then: refused by policy, column still present, output names the step
    assert code == 2, out
    assert "email" in _customer_columns(db_path)
    lowered = out.lower()
    assert "email" in lowered, out
    assert "drop" in lowered, out

    # And: with --allow-destructive it succeeds and the column is gone
    code, out = _run(["apply", "--allow-destructive"], project_dir, capfd)
    assert code == 0, out
    columns = _customer_columns(db_path)
    assert "email" not in columns
    assert "id" in columns
    assert "full_name" in columns