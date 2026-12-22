# hotdocs-criterion: sha256:d78723e08a776e24eca32c7d05d89115c3d8924d53ee99112329b44d3df1bd7f
"""CS-SAFE-012: two unique keys that DuckDB gives one name still converge.

Given, for each of a duckdb target and a postgres target, a project with
the entity "pair" (columns id bigint primary key, a_b integer, c integer,
a integer and b_c integer) and the unique_keys uq_one on [a_b, c] and
uq_two on [a, b_c], which DuckDB gives one name.
When "dmt apply" runs, then "dmt plan --detailed-exitcode".
Then the apply exits 0 and its output contains "Converged", and the plan
exits 0.
"""

import json
import os
import uuid
from pathlib import Path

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


def _yaml_str(value):
    # A JSON string is a valid YAML double-quoted scalar.
    return json.dumps(str(value))


def _write_project(project_dir, output_lines):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        profiles = profiles + "      " + key + ": " + value + "\n"
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project_dir / "models" / "pair.yml").write_text(MODEL_YML, encoding="utf-8")


@pytest.fixture(params=["duckdb", "postgres"])
def project(request, tmp_path):
    adapter = request.param
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    if adapter == "duckdb":
        _write_project(
            project_dir,
            [
                ("type", "duckdb"),
                ("path", _yaml_str(str((project_dir / "dev.duckdb").resolve()))),
                ("schema", "main"),
            ],
        )
        yield project_dir
        return

    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_cs_safe_012_" + uuid.uuid4().hex[:12]
    _write_project(
        project_dir,
        [
            ("type", "postgres"),
            ("dsn", _yaml_str(dsn)),
            ("schema", schema),
        ],
    )
    try:
        yield project_dir
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def test_cs_safe_012_unique_keys_sharing_duckdb_name_converge(project, capfd):
    apply_code, apply_out = _run(capfd, project, "apply")
    assert apply_code == 0, apply_out
    assert "Converged" in apply_out, apply_out

    plan_code, plan_out = _run(capfd, project, "plan", "--detailed-exitcode")
    assert plan_code == 0, plan_out