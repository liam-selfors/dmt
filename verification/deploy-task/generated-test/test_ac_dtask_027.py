# hotdocs-criterion: sha256:dadf7e585d00ad66989aa5141132300a3e6e5836b7cd0229b7d56d733012ffa3
"""AC-DTASK-027: a plan that adds required columns to a table with rows is refused (R-DTASK-015)."""

import json
import os

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


MSG_TAIL = (
    ": the table has rows, and the column is not nullable and has no default. "
    "Give it a default, or add it as nullable, fill it, and then set nullable: false."
)
AGE_MSG = "Cannot add main.customer.age" + MSG_TAIL
EMAIL_MSG = "Cannot add main.customer.email" + MSG_TAIL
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


def _columns(db_path):
    con = duckdb.connect(db_path)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_schema) = 'main' AND lower(table_name) = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return sorted(r[0].lower() for r in rows)


def _sql(db_path, statement):
    con = duckdb.connect(db_path)
    try:
        con.execute(statement)
    finally:
        con.close()


def _assert_refusal_lines(err):
    lines = err.splitlines()
    age_idx = [i for i, line in enumerate(lines) if AGE_LINE in line]
    email_idx = [i for i, line in enumerate(lines) if EMAIL_LINE in line]
    assert age_idx, err
    assert email_idx, err
    assert age_idx[0] < email_idx[0], err
    assert "main.customer.note" not in err, err


def _read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def test_ac_dtask_027_refuses_required_columns_on_table_with_rows(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project = tmp_path / "shop"
    project.mkdir()
    (project / "models").mkdir()
    db_path = str(tmp_path / "dev.duckdb")

    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n", encoding="utf-8")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    model_file = project / "models" / "customer.yml"
    model_file.write_text(MODEL_V1, encoding="utf-8")

    monkeypatch.chdir(project)
    d = str(project)
    target = project / "target"

    # Given: applied once, then a row inserted
    assert deploy_task.main(["apply", "--project-dir", d]) == 0
    capsys.readouterr()
    assert _columns(db_path) == ["id"]
    _sql(db_path, "INSERT INTO main.customer (id) VALUES (1)")

    # columns added to the entity
    model_file.write_text(MODEL_V2, encoding="utf-8")

    # plan.json and plan.sql deleted, then an empty plan.sql written
    for name in ("plan.json", "plan.sql"):
        p = target / name
        if p.exists():
            p.unlink()
    target.mkdir(exist_ok=True)
    (target / "plan.sql").write_text("", encoding="utf-8")

    # When: plan
    rc = deploy_task.main(["plan", "--project-dir", d])
    out, err = capsys.readouterr()
    assert rc == 2, (out, err)
    _assert_refusal_lines(err)
    assert "ALTER TABLE" not in out
    assert not (target / "plan.sql").exists()
    plan_json = _read_json(str(target / "plan.json"))
    assert isinstance(plan_json, dict)
    assert "metadata" in plan_json
    assert plan_json["project_name"] == "shop"
    assert "steps" not in plan_json
    assert plan_json["refusals"] == EXPECTED_REFUSALS

    # plan --detailed-exitcode
    rc = deploy_task.main(["plan", "--project-dir", d, "--detailed-exitcode"])
    out, err = capsys.readouterr()
    assert rc == 2, (out, err)
    plan_json = _read_json(str(target / "plan.json"))
    assert "steps" not in plan_json
    assert plan_json["refusals"] == EXPECTED_REFUSALS

    # apply --plan target/plan.json
    rc = deploy_task.main(["apply", "--project-dir", d, "--plan", "target/plan.json"])
    out, err = capsys.readouterr()
    assert rc == 2, (out, err)
    _assert_refusal_lines(err)
    assert _columns(db_path) == ["id"]

    # apply (computed on the connection)
    rr_path = target / "run_results.json"
    if rr_path.exists():
        rr_path.unlink()
    rc = deploy_task.main(["apply", "--project-dir", d])
    out, err = capsys.readouterr()
    assert rc == 2, (out, err)
    _assert_refusal_lines(err)
    assert _columns(db_path) == ["id"]
    rr = _read_json(str(rr_path))
    assert rr["command"] == "apply"
    assert rr["status"] == "refused"
    assert not rr.get("results")

    # plan --offline checks nothing
    rc = deploy_task.main(["plan", "--project-dir", d, "--offline"])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)

    # after the row is deleted, apply succeeds
    _sql(db_path, "DELETE FROM main.customer")
    rc = deploy_task.main(["apply", "--project-dir", d])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)
    assert _columns(db_path) == sorted(["id", "email", "age", "note"])