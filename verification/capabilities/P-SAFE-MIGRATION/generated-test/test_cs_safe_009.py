# hotdocs-criterion: sha256:3b57019343daa78b5879898518ac49a92962ae1b071c7cad1f1696ed580a8f25
import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"
CHECK_NAME = "ck_stake_" + ("x" * 60)


def _psycopg():
    return pytest.importorskip("psycopg")


@pytest.fixture
def pg_schema():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = _psycopg()
    schema = "dmt_cs_safe_009_" + uuid.uuid4().hex[:12]
    yield dsn, schema
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


def _write_project(project_dir, dsn, schema):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + json.dumps(dsn) + "\n"
            "      schema: " + json.dumps(schema) + "\n"
        )
    models = os.path.join(project_dir, "models")
    os.makedirs(models, exist_ok=True)
    with open(os.path.join(models, "stake.yml"), "w") as f:
        f.write(
            "version: 1\n"
            "entities:\n"
            "  - name: stake\n"
            "    columns:\n"
            "      - name: id\n"
            "        type: bigint\n"
            "        primary_key: true\n"
            "      - name: closed_by_side_of_the_user\n"
            "        type: string(4)\n"
            "      - name: closed_popularity_of_the_subject\n"
            "        type: bigint\n"
            "    indexes:\n"
            "      - columns: [closed_by_side_of_the_user, closed_popularity_of_the_subject]\n"
            "    checks:\n"
            "      - name: " + json.dumps(CHECK_NAME) + "\n"
            "        expression: " + json.dumps("id > 0") + "\n"
        )


def _run(capsys, verb_args, project_dir):
    capsys.readouterr()
    argv = list(verb_args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_009_long_names_truncated_by_postgres_converge(tmp_path, capsys, pg_schema):
    dsn, schema = pg_schema
    project_dir = str(tmp_path)
    _write_project(project_dir, dsn, schema)

    apply_code, apply_out = _run(capsys, ["apply"], project_dir)
    assert apply_code == 0, apply_out
    assert "Converged" in apply_out, apply_out

    plan_code, plan_out = _run(capsys, ["plan", "--detailed-exitcode"], project_dir)
    assert plan_code == 0, plan_out

    # PostgreSQL keeps only the first 63 characters of the check's name.
    psycopg = _psycopg()
    with psycopg.connect(dsn, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT c.conname FROM pg_constraint c "
            "JOIN pg_class t ON t.oid = c.conrelid "
            "JOIN pg_namespace n ON n.oid = t.relnamespace "
            "WHERE n.nspname = %s AND t.relname = 'stake' AND c.contype = 'c'",
            (schema,),
        ).fetchall()
    names = [r[0] for r in rows]
    assert CHECK_NAME[:63] in names, names