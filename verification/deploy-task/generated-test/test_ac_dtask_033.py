# hotdocs-criterion: sha256:932585e38358a175d9664a4fdb9195eb506080b94d789c611206d3b81cee4e18
"""AC-DTASK-033: `dmt test` on postgres addresses a table and column stored
with a name the platform would fold differently ("Customer", "Email"), so the
unique-key integrity test reaches them and FAILs rather than ERRORs."""

import json
import os
import re
import uuid

import pytest

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dsn():
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    return dsn


def _psycopg():
    try:
        import psycopg  # noqa: F401
    except Exception:  # pragma: no cover - environment dependent
        pytest.skip("psycopg is not installed")
    import psycopg
    return psycopg


@pytest.fixture
def pg_schema():
    dsn = _dsn()
    psycopg = _psycopg()
    schema = "dmt_ac033_" + uuid.uuid4().hex[:12]
    conn = psycopg.connect(dsn, autocommit=True)
    try:
        conn.execute("CREATE SCHEMA " + schema)
        conn.execute(
            "CREATE TABLE " + schema + '."Customer" '
            '(id bigint PRIMARY KEY, "Email" text)'
        )
        conn.execute(
            "INSERT INTO " + schema + '."Customer" (id, "Email") '
            "VALUES (1, 'a'), (2, 'a')"
        )
    except Exception:
        conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        conn.close()
        raise
    try:
        yield dsn, schema
    finally:
        try:
            conn.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        finally:
            conn.close()


def _write_project(project_dir, dsn, schema):
    name = "ac033"
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: " + name + "\n")
        f.write("config-version: 1\n")
        f.write("profile: " + name + "\n")

    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(name + ":\n")
        f.write("  target: dev\n")
        f.write("  outputs:\n")
        f.write("    dev:\n")
        f.write("      type: postgres\n")
        f.write("      dsn: " + json.dumps(dsn) + "\n")
        f.write("      schema: " + schema + "\n")

    models = os.path.join(project_dir, "models")
    os.makedirs(models)
    with open(os.path.join(models, "customer.yml"), "w") as f:
        f.write(
            "version: 1\n"
            "entities:\n"
            "  - name: Customer\n"
            "    schema: " + schema + "\n"
            "    columns:\n"
            "      - name: id\n"
            "        type: bigint\n"
            "        primary_key: true\n"
            "      - name: Email\n"
            "        type: string\n"
            "    unique_keys:\n"
            "      - columns: [Email]\n"
            "        enforcement: test\n"
        )


_ZERO_ERROR = re.compile(r"(\bERROR\s*[=:]\s*0\b)|(\b0\s+ERRORS?\b)", re.IGNORECASE)


def _is_error_line(line):
    stripped = line.strip()
    if stripped.lower().startswith("error:"):
        return True
    if re.search(r"\bERROR\b", line):
        # A summary such as "ERROR=0" or "0 ERROR" is not an ERROR line.
        if _ZERO_ERROR.search(line) and not re.search(
            r"\bERROR\b(?!\s*[=:]\s*0\b)", _ZERO_ERROR.sub("", line)
        ):
            return False
        return True
    return False


def _is_fail_line_for_unique_email(line):
    if not re.search(r"\bFAIL\b", line):
        return False
    low = line.lower()
    return "email" in low and ("unique" in low or "uq_" in low)


def test_dmt_test_reaches_stored_names_and_fails_unique_key(
    pg_schema, tmp_path, capsys, monkeypatch
):
    dsn, schema = pg_schema
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(str(project_dir), dsn, schema)

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    code = deploy_task.main(
        [
            "test",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err
    lines = output.splitlines()

    assert code == 1, output

    error_lines = [line for line in lines if _is_error_line(line)]
    assert error_lines == [], output

    unique_fail_lines = [line for line in lines if _is_fail_line_for_unique_email(line)]
    assert len(unique_fail_lines) == 1, output

    run_results_path = project_dir / "target" / "run_results.json"
    if run_results_path.is_file():
        data = json.loads(run_results_path.read_text())
        assert field(data, "status") == "fail", data
        results = field(data, "results")
        assert all(field(r, "status") != "error" for r in results), data
        unique_results = [
            r
            for r in results
            if field(r, "kind") == "unique" and field(r, "status") == "fail"
        ]
        assert len(unique_results) == 1, data