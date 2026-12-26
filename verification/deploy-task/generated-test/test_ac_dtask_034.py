# hotdocs-criterion: sha256:fdc295c5198b762c8d45259bc0a441dc091c2f0a3dafc7921c5244593984fd17
import json
import os
import uuid

import pytest

import deploy_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"
EXPECTED = "could not create extension dmt_no_such_extension: the role needs the right to create it"


def _drop_schema(dsn, schema):
    try:
        import psycopg  # noqa: WPS433
    except Exception:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


@pytest.fixture
def pg_dsn():
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    return dsn


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_apply_failing_create_extension_prints_hint(tmp_path, pg_dsn, capfd, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    schema = "dmt_ac034_" + uuid.uuid4().hex[:10]
    project_dir = tmp_path / "proj"
    profiles_dir = tmp_path / "profiles"

    _write(
        project_dir / "dmt_project.yml",
        "name: ext_test\n"
        "config-version: 1\n"
        "profile: ext_test\n"
        "postgres:\n"
        "  extensions: [dmt_no_such_extension]\n",
    )
    _write(
        project_dir / "models" / "items.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: items\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "        primary_key: true\n",
    )
    _write(
        profiles_dir / "profiles.yml",
        "ext_test:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(pg_dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
    )

    try:
        code = deploy_task.main(
            [
                "apply",
                "--project-dir", str(project_dir),
                "--profiles-dir", str(profiles_dir),
                "--target", "dev",
            ]
        )
        captured = capfd.readouterr()
    finally:
        _drop_schema(pg_dsn, schema)

    output = captured.out + captured.err
    assert code == 1, output
    assert EXPECTED in output, output