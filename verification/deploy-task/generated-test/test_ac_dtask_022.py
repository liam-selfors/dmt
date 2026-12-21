# hotdocs-criterion: sha256:baae34fe49d83b9ebb6fd1f415052c13d39e60f4c8b1032cbfff39d226279e6b
import json
import os

import duckdb
import pytest

import deploy_task


MODEL_NULLABLE = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
)

MODEL_NOT_NULL = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
    "        nullable: false\n"
)


def _write_project(project_dir, db_path):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )
    with open(os.path.join(project_dir, "models", "customer.yml"), "w") as f:
        f.write(MODEL_NULLABLE)


def _name_is_nullable(db_path):
    con = duckdb.connect(database=db_path)
    try:
        rows = con.execute(
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE lower(table_schema) = 'main' AND lower(table_name) = 'customer' "
            "AND lower(column_name) = 'name'"
        ).fetchall()
    finally:
        con.close()
    assert len(rows) == 1
    value = rows[0][0]
    if isinstance(value, bool):
        return value
    return str(value).upper() == "YES"


def test_ac_dtask_022_preflight_refuses_apply_and_offline_conflict(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir = str(tmp_path / "shop")
    db_path = str(tmp_path / "shop.duckdb")
    _write_project(project_dir, db_path)

    # Apply once.
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    capsys.readouterr()
    assert rc == 0

    # Insert a row with a NULL name.
    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id, email, name) VALUES (2, 'b@x', NULL)")
    finally:
        con.close()

    # Change name to nullable: false.
    with open(os.path.join(project_dir, "models", "customer.yml"), "w") as f:
        f.write(MODEL_NOT_NULL)

    rc = deploy_task.main(["apply", "--project-dir", project_dir, "--preflight"])
    captured = capsys.readouterr()
    assert rc == 2
    assert "Apply refused: existing rows violate constraints the plan would enforce" in captured.err
    assert _name_is_nullable(db_path) is True

    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--preflight", "--offline"])
    captured = capsys.readouterr()
    assert rc == 3
    assert "--preflight needs a connection; it cannot be combined with --offline" in captured.err