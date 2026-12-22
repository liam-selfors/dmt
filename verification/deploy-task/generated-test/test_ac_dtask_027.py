# hotdocs-criterion: sha256:3c55d445ff2d62082b256f388e27d2dbf1efc558fce06b19171539b5146381b2
import json
import os
from pathlib import Path

import duckdb
import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MODEL_BEFORE = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
)

MODEL_AFTER = (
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


def message_for(column):
    return (
        "Cannot add main.customer." + column + ": the table has rows, and the column "
        "is not nullable and has no default. Give it a default, or add it as "
        "nullable, fill it, and then set nullable: false."
    )


def write_project(project_dir, db_path):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(str(db_path)) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "customer.yml").write_text(MODEL_BEFORE, encoding="utf-8")


def columns_of(db_path):
    con = duckdb.connect(database=str(db_path))
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE lower(table_schema) = 'main' AND lower(table_name) = 'customer'"
        ).fetchall()
    finally:
        con.close()
    return sorted(r[0].lower() for r in rows)


def run_sql(db_path, sql):
    con = duckdb.connect(database=str(db_path))
    try:
        con.execute(sql)
    finally:
        con.close()


def test_ac_dtask_027_required_column_on_table_with_rows_is_refused(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = tmp_path / "shop"
    db_path = tmp_path / "dev.duckdb"
    write_project(project_dir, db_path)
    d = str(project_dir)

    # Given: applied once
    assert deploy_task.main(["apply", "--project-dir", d]) == 0
    capsys.readouterr()
    assert columns_of(db_path) == ["id"]

    # row (1) inserted
    run_sql(db_path, "INSERT INTO main.customer (id) VALUES (1)")

    # columns added to the entity
    (project_dir / "models" / "customer.yml").write_text(MODEL_AFTER, encoding="utf-8")

    plan_json = project_dir / "target" / "plan.json"
    if plan_json.exists():
        plan_json.unlink()
    assert not plan_json.exists()

    age_msg = message_for("age")
    email_msg = message_for("email")

    # When: plan
    rc = deploy_task.main(["plan", "--project-dir", d])
    out, err = capsys.readouterr()
    assert rc == 1, (out, err)
    assert age_msg in err, err
    assert email_msg in err, err
    assert err.index(age_msg) < err.index(email_msg), err
    assert "Cannot add main.customer.note" not in err, err
    assert "ALTER TABLE" not in out, out
    assert not plan_json.exists()

    # And: apply is refused
    rc = deploy_task.main(["apply", "--project-dir", d])
    out, err = capsys.readouterr()
    assert rc == 2, (out, err)
    assert age_msg in err, err
    assert email_msg in err, err
    assert err.index(age_msg) < err.index(email_msg), err
    assert "Cannot add main.customer.note" not in err, err
    assert columns_of(db_path) == ["id"]

    run_results_path = project_dir / "target" / "run_results.json"
    assert run_results_path.is_file()
    rr = json.loads(run_results_path.read_text(encoding="utf-8"))
    assert field(rr, "command") == "apply"
    assert field(rr, "status") == "refused"
    assert field(rr, "results") == []

    # And: --offline checks nothing
    rc = deploy_task.main(["plan", "--project-dir", d, "--offline"])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)

    # And: after the row is deleted, apply succeeds
    run_sql(db_path, "DELETE FROM main.customer")
    rc = deploy_task.main(["apply", "--project-dir", d])
    out, err = capsys.readouterr()
    assert rc == 0, (out, err)
    assert columns_of(db_path) == sorted(["id", "email", "age", "note"])