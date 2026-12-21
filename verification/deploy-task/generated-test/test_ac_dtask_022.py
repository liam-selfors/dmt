# hotdocs-criterion: sha256:1de167ab225611cc1f3766d47724718985c06d17df8c7c6023c189b301e264f1
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "customer.yml"), "w") as f:
        f.write(MODEL_NULLABLE)


def _name_is_nullable(duckdb, db_path):
    con = duckdb.connect(database=db_path, read_only=True)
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


def test_ac_dtask_022_preflight_refuses_and_records_refused(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    db_path = str(tmp_path / "dev.duckdb")
    _write_project(project_dir, db_path)
    monkeypatch.chdir(project_dir)

    # Apply once.
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    assert rc == 0, capsys.readouterr()
    capsys.readouterr()

    # Insert a row with NULL name.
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
    assert rc == 2, captured
    assert (
        "Apply refused: existing rows violate constraints the plan would enforce"
        in captured.err
    )

    assert _name_is_nullable(duckdb, db_path) is True

    rr_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path) as f:
        rr = json.load(f)
    assert rr["command"] == "apply"
    assert rr["status"] == "refused"
    assert rr["results"] == []

    # plan --preflight --offline is a usage error.
    rc = deploy_task.main(
        ["plan", "--project-dir", project_dir, "--preflight", "--offline"]
    )
    captured = capsys.readouterr()
    assert rc == 3, captured
    assert (
        "--preflight needs a connection; it cannot be combined with --offline"
        in captured.err
    )