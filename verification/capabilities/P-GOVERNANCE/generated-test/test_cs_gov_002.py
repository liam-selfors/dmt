# hotdocs-criterion: sha256:7dd02c1f1f35e39bfe99b27a72053b8fec78f004a773445b3445d4fb4f7a9d2b
"""CS-GOV-002: secrets never appear in `dmt debug --log-format json` output.

Given a postgres target whose password is "s3cr3t-Value-91"
When "dmt debug --log-format json" runs
Then no line of its output contains "s3cr3t-Value-91"
"""

import os
import re
import uuid
from urllib.parse import urlsplit, urlunsplit

import pytest

import compile_task  # noqa: F401  (module under test bundle)
import deploy_task
import dmt_cli  # noqa: F401
import dmt_logging
import model_linter  # noqa: F401


SECRET = "s3cr3t-Value-91"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dsn_with_password(dsn, password):
    """Return the DSN with its password replaced by `password`."""
    dsn = dsn.strip()
    if "://" in dsn:
        parts = urlsplit(dsn)
        netloc = parts.netloc
        if "@" in netloc:
            userinfo, hostinfo = netloc.rsplit("@", 1)
            user = userinfo.split(":", 1)[0] or "dmt"
        else:
            hostinfo = netloc
            user = "dmt"
        new_netloc = user + ":" + password + "@" + hostinfo
        return urlunsplit((parts.scheme, new_netloc, parts.path, parts.query, parts.fragment))
    # libpq key=value form
    stripped = re.sub(r"(?:^|\s)password\s*=\s*('(?:[^'\\]|\\.)*'|\S+)", " ", dsn).strip()
    if stripped:
        return stripped + " password=" + password
    return "password=" + password


def _yaml_single_quoted(text):
    return "'" + text.replace("'", "''") + "'"


def _drop_schema_best_effort(dsn, schema):
    sql = "DROP SCHEMA IF EXISTS " + '"' + schema + '"' + " CASCADE"
    try:
        import psycopg  # type: ignore

        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(sql)
    except Exception:
        pass


@pytest.fixture
def postgres_dsn():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    return dsn


def test_cs_gov_002_debug_json_output_never_contains_password(tmp_path, capfd, postgres_dsn):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    schema = "dmt_cs_gov_002_" + uuid.uuid4().hex[:12]

    secret_dsn = _dsn_with_password(postgres_dsn, SECRET)
    assert SECRET in secret_dsn

    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      dsn: " + _yaml_single_quoted(secret_dsn) + "\n"
        + "      schema: " + schema + "\n",
        encoding="utf-8",
    )
    models_dir = project_dir / "models"
    models_dir.mkdir()
    (models_dir / "orders.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: orders\n"
        + "    description: Customer orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n",
        encoding="utf-8",
    )

    dmt_logging.reset()
    capfd.readouterr()
    try:
        argv = [
            "debug",
            "--log-format",
            "json",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
        try:
            deploy_task.main(argv)
        except SystemExit:
            pass
        captured = capfd.readouterr()
    finally:
        dmt_logging.reset()
        _drop_schema_best_effort(postgres_dsn, schema)

    output = captured.out + captured.err
    assert output.strip(), "dmt debug produced no output at all"

    offending = [line for line in output.splitlines() if SECRET in line]
    assert offending == [], "password leaked in output lines: " + repr(offending)
    assert SECRET not in output