# hotdocs-criterion: sha256:def9da39e3d577a2aa42b94c7db9cecc8147034e195a1f5680d43509a26437d5
import json
import os

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


AGE_MSG = (
    "Cannot add main.customer.age: the table has rows, and the column is not "
    "nullable and has no default. Give it a default, or add it as nullable, "
    "fill it, and then set nullable: false."
)
EMAIL_MSG = (
    "Cannot add main.customer.email: the table has rows, and the column is not "
    "nullable and has no default. Give it a default, or add it as nullable, "
    "fill it, and then set nullable: false."
)
AGE_LINE = "models/customer.yml: error E501: " + AGE_MSG
EMAIL_LINE = "models/customer.yml: error E501: " + EMAIL_MSG

EXPECTED_REFUSALS = [
    {
        "code": "E501",
        "relation_key": "main.customer",
        "column": "age",
        "path": "models/customer.yml",
        "message": AGE_MSG,
    },
    {
        "code": "E501",
        "relation_key": "main.customer",
        "column": "email",
        "path": "models/customer.yml",
        "message": EMAIL_MSG,
    },
]

MODEL_V1 = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
)

MODEL_V2 = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "        nullable: false\n"
    "      - name: age\n"
    "        type: integer\n"
    "        nullable: false\n"
    "      - name: note\n"
    "        type: string\n"
    "        nullable: true\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _columns(db_path):
    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_schema) = 'main' AND lower(table_name) = 'customer' "
            "ORDER BY ordinal_position"
        ).fetchall()
    finally:
        con.close()
    return [r[0].lower() for r in rows]


def _exec(db_path, sql):
    con = duckdb.connect(db_path)
    try:
        con.execute(sql)
    finally:
        con.close()


def _assert_two_lines(stderr):
    assert AGE_LINE in stderr, stderr
    assert EMAIL_LINE in stderr, stderr
    assert stderr.index(AGE_LINE) < stderr.index(EMAIL_LINE), stderr
    assert "main.customer.note" not in stderr, stderr


def _read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def test_ac_dtask_027_refuses_required_columns_on_table_with_rows(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = tmp_path / "shop"
    project.mkdir()
    d = str(project)
    db_path = str(tmp_path / "dev.duckdb")

    _write(os.path.join(d, "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(
        os.path.join(d, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + json.dumps(db_path) + "\n",
    )
    _write(os.path.join(d, "models", "customer.yml"), MODEL_V1)
    monkeypatch.chdir(d)

    # Given: applied once
    assert deploy_task.main(["apply", "--project-dir", d]) == 0
    capsys.readouterr()
    assert _columns(db_path) == ["id"]

    # row (1) inserted
    _exec(db_path, "INSERT INTO main.customer (id) VALUES (1)")

    # columns added
    _write(os.path.join(d, "models", "customer.yml"), MODEL_V2)

    target = os.path.join(d, "target")
    plan_json = os.path.join(target, "plan.json")
    plan_sql = os.path.join(target, "plan.sql")
    for p in (plan_json, plan_sql):
        if os.path.exists(p):
            os.remove(p)
    os.makedirs(target, exist_ok=True)
    _write(plan_sql, "")

    # When: plan
    rc = deploy_task.main(["plan", "--project-dir", d])
    out, err = capsys.readouterr()
    assert rc == 2, (out, err)
    _assert_two_lines(err)
    assert "ALTER TABLE" not in out
    assert not os.path.exists(plan_sql)
    data = _read_json(plan_json)
    assert isinstance(data.get("metadata"), dict)
    assert data["project_name"] == "shop"
    assert "steps" not in data
    assert data["refusals"] == EXPECTED_REFUSALS

    # plan --detailed-exitcode
    rc = deploy_task.main(["plan", "--project-dir", d, "--detailed-exitcode"])
    out, err = capsys.readouterr()
    assert rc == 2, (out, err)
    data = _read_json(plan_json)
    assert data["refusals"] == EXPECTED_REFUSALS
    assert "steps" not in data

    # apply --plan target/plan.json
    rc = deploy_task.main(
        ["apply", "--project-dir", d, "--plan", "target/plan.json"]
    )
    out, err = capsys.readouterr()
    assert rc == 2, (out, err)
    _assert_two_lines(err)
    assert _columns(db_path) == ["id"]

    # apply (no saved plan)
    rc = deploy_task.main(["apply", "--project-dir", d])
    out, err = capsys.readouterr()
    assert rc == 2, (out, err)
    _assert_two_lines(err)
    assert _columns(db_path) == ["id"]
    rr = _read_json(os.path.join(target, "run_results.json"))
    assert rr["command"] == "apply"
    assert rr["status"] == "refused"
    assert not rr.get("results")

    # plan --offline checks nothing
    rc = deploy_task.main(["plan", "--project-dir", d, "--offline"])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)

    # after the row is deleted, apply succeeds
    _exec(db_path, "DELETE FROM main.customer")
    rc = deploy_task.main(["apply", "--project-dir", d])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)
    assert sorted(_columns(db_path)) == sorted(["id", "email", "age", "note"])