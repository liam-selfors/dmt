# hotdocs-criterion: sha256:224e4fe37dbd7604285a958873331c4f92331509f219b2239b0b9f1da4935143
import json
import os

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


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


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(root):
    project = os.path.join(str(root), "shop")
    os.makedirs(project)
    db_path = os.path.join(project, "dev.duckdb")
    write(os.path.join(project, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    write(
        os.path.join(project, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    write(os.path.join(project, "models", "customer.yml"), MODEL_NULLABLE)
    return project, db_path


def name_is_nullable(db_path):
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


def test_ac_dtask_022_preflight_refuses_apply(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project, db_path = make_project(tmp_path)
    common = ["--project-dir", project, "--profiles-dir", project]

    # Given: applied once
    rc = deploy_task.main(["apply"] + common)
    first = capsys.readouterr()
    assert rc == 0, first.err

    # a row with NULL name
    con = duckdb.connect(database=db_path)
    try:
        con.execute("INSERT INTO main.customer (id, email, name) VALUES (2, 'b@x', NULL)")
    finally:
        con.close()

    # name changed to nullable: false
    write(os.path.join(project, "models", "customer.yml"), MODEL_NOT_NULL)

    # When
    rc = deploy_task.main(["apply"] + common + ["--preflight"])
    out = capsys.readouterr()

    # Then
    assert rc == 2, out.err
    assert "Apply refused: existing rows violate constraints the plan would enforce" in out.err
    assert name_is_nullable(db_path)

    rr_path = os.path.join(project, "target", "run_results.json")
    assert os.path.isfile(rr_path)
    with open(rr_path, encoding="utf-8") as fh:
        rr = json.load(fh)
    assert rr["command"] == "apply"
    assert rr["status"] == "refused"
    assert rr["results"] == []

    # And: plan --preflight --offline is a usage error
    rc = deploy_task.main(["plan"] + common + ["--preflight", "--offline"])
    out = capsys.readouterr()
    assert rc == 3
    assert "--preflight needs a connection; it cannot be combined with --offline" in out.err