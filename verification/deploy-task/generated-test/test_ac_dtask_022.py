# hotdocs-criterion: sha256:cd6035c04e6aa4ef7bf15bc27816788a8951671651405fe12c7eb2136ddaeca4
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


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    db_path = str(project / "dev.duckdb")
    _write(str(project / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n"
    )
    _write(str(project / "profiles.yml"), profiles)
    _write(str(project / "models" / "customer.yml"), MODEL_NULLABLE)
    return str(project), db_path


def _name_is_nullable(duckdb, db_path):
    con = duckdb.connect(database=db_path, read_only=False)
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
    if isinstance(value, str):
        return value.upper() == "YES"
    return bool(value)


def test_ac_dtask_022_preflight_refuses_and_offline_conflict(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir, db_path = _make_project(tmp_path)
    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given: the project applied once
    rc = deploy_task.main(["apply"] + common)
    assert rc == 0, capsys.readouterr()

    # then row (2, 'b@x', NULL) inserted into main.customer
    con = duckdb.connect(database=db_path, read_only=False)
    try:
        con.execute("INSERT INTO main.customer (id, email, name) VALUES (2, 'b@x', NULL)")
    finally:
        con.close()
    assert _name_is_nullable(duckdb, db_path)

    # then name changed to nullable: false
    _write(os.path.join(project_dir, "models", "customer.yml"), MODEL_NOT_NULL)

    capsys.readouterr()

    # When: apply --preflight
    rc = deploy_task.main(["apply"] + common + ["--preflight"])
    captured = capsys.readouterr()

    # Then
    assert rc == 2, captured
    assert (
        "Apply refused: existing rows violate constraints the plan would enforce"
        in captured.err
    )
    assert _name_is_nullable(duckdb, db_path)

    run_results_path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(run_results_path)
    with open(run_results_path, encoding="utf-8") as fh:
        rr = json.load(fh)
    assert rr["command"] == "apply"
    assert rr["status"] == "refused"
    assert rr["results"] == []

    # And: plan --preflight --offline is a usage error
    rc = deploy_task.main(["plan"] + common + ["--preflight", "--offline"])
    captured = capsys.readouterr()
    assert rc == 3, captured
    assert (
        "--preflight needs a connection; it cannot be combined with --offline"
        in captured.err
    )