# hotdocs-criterion: sha256:301e05adfa17e8a9c59f44f641c3858eb92c6e5e8bbe3dfff23a6d20d3f1a265
"""CS-SAFE-003: a changed check expression is planned, and the plan output
shows the new check and the old one, with no "-- [" line repeated.

Runs for a duckdb target and, when DMT_TEST_POSTGRES_DSN is set, a postgres
target.
"""

import json
import os
import uuid

import pytest

import deploy_task


OLD_CHECK = "hours > 0 and hours <= 24"
NEW_CHECK = "hours > 0 and hours <= 20"


def _q(value):
    # A JSON string is a valid YAML scalar.
    return json.dumps(value)


def _write_project(project_dir, output_lines):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        profiles += "      " + key + ": " + _q(value) + "\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(profiles)
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)


def _write_model(project_dir, check_expression):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: time_entry\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: hours\n"
        "        type: integer\n"
        "    checks:\n"
        "      - expression: " + _q(check_expression) + "\n"
    )
    with open(os.path.join(project_dir, "models", "time_entry.yml"), "w") as f:
        f.write(text)


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, (captured.out or "") + (captured.err or "")


def _drop_pg_schema(dsn, schema):
    try:
        import psycopg
    except ImportError:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema.replace('"', '""') + '" CASCADE')
    except Exception:
        pass


@pytest.fixture(params=["duckdb", "postgres"])
def project(request, tmp_path):
    project_dir = str(tmp_path.resolve())
    if request.param == "duckdb":
        _write_project(project_dir, [
            ("type", "duckdb"),
            ("path", os.path.join(project_dir, "dev.duckdb")),
            ("schema", "main"),
        ])
        yield project_dir
        return
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    schema = "dmt_cs_safe_003_" + uuid.uuid4().hex[:12]
    _write_project(project_dir, [
        ("type", "postgres"),
        ("dsn", dsn),
        ("schema", schema),
    ])
    try:
        yield project_dir
    finally:
        _drop_pg_schema(dsn, schema)


def test_cs_safe_003_changed_check_shows_new_and_old(project, capfd):
    _write_model(project, OLD_CHECK)

    code, out = _run(capfd, project, "apply")
    assert code == 0, out
    assert "Converged" in out, out

    code, out = _run(capfd, project, "plan", "--detailed-exitcode")
    assert code == 0, out

    _write_model(project, NEW_CHECK)

    code, out = _run(capfd, project, "plan", "--detailed-exitcode")
    assert code == 2, out

    labelled = [
        line.strip() for line in out.splitlines()
        if line.lstrip().startswith("-- [")
    ]
    assert labelled, out
    assert any("20" in line for line in labelled), out
    assert any("24" in line for line in labelled), out

    seen = set()
    duplicates = []
    for line in labelled:
        if line in seen:
            duplicates.append(line)
        seen.add(line)
    assert not duplicates, "repeated '-- [' lines: " + repr(duplicates) + "\n" + out