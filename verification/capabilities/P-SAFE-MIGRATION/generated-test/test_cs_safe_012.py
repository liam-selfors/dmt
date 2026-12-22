# hotdocs-criterion: sha256:8a076e352c9ac5975325675640c9dc8574771c53f35761fc432e0a49686c7156
import os
import uuid

import pytest

import deploy_task


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: pair\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: a_b\n"
    "        type: integer\n"
    "      - name: c\n"
    "        type: integer\n"
    "      - name: a\n"
    "        type: integer\n"
    "      - name: b_c\n"
    "        type: integer\n"
    "    unique_keys:\n"
    "      - name: uq_one\n"
    "        columns: [a_b, c]\n"
    "      - name: uq_two\n"
    "        columns: [a, b_c]\n"
)


def _write_project(project_dir, adapter):
    project_dir = str(project_dir)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "models", "pair.yml"), "w") as fh:
        fh.write(MODEL_YML)

    schema = None
    if adapter == "duckdb":
        db_path = os.path.join(os.path.abspath(project_dir), "dev.duckdb")
        output = (
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(db_path) + "\n"
            "      schema: main\n"
        )
    else:
        dsn = os.environ["DMT_TEST_POSTGRES_DSN"]
        schema = "dmt_cs_safe_012_" + uuid.uuid4().hex[:12]
        output = (
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + repr(dsn) + "\n"
            "      schema: " + schema + "\n"
        )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n" + output
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    return schema


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _drop_pg_schema(schema):
    try:
        import psycopg
    except Exception:
        return
    try:
        with psycopg.connect(os.environ["DMT_TEST_POSTGRES_DSN"], autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_safe_012_two_unique_keys_converge(adapter, tmp_path, capfd):
    if adapter == "postgres" and not os.environ.get("DMT_TEST_POSTGRES_DSN"):
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    schema = _write_project(project_dir, adapter)

    try:
        apply_code, apply_out = _run(capfd, project_dir, "apply")
        assert apply_code == 0, apply_out
        assert "Converged" in apply_out, apply_out

        plan_code, plan_out = _run(capfd, project_dir, "plan", "--detailed-exitcode")
        assert plan_code == 0, plan_out
    finally:
        if schema is not None:
            _drop_pg_schema(schema)