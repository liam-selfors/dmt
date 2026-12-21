# hotdocs-criterion: sha256:2ed3f6402493de03f7f93afd6e79e4a79339fa93b641347f414d787e1c6c5b6a
"""CS-GOV-002: `dmt debug --log-format json` never prints a postgres target's password."""

import json
import os
import re
from urllib.parse import urlsplit, urlunsplit

import pytest

import compile_task  # noqa: F401  (component interface bundle)
import deploy_task
import dmt_cli  # noqa: F401
import dmt_logging
import model_linter  # noqa: F401


SECRET = "s3cr3t-Value-91"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def dsn_with_password(dsn, password):
    """Return the DSN with its password replaced by (or set to) `password`."""
    if "://" in dsn:
        parts = urlsplit(dsn)
        netloc = parts.netloc
        hostpart = netloc.rsplit("@", 1)[1] if "@" in netloc else netloc
        userinfo = netloc.rsplit("@", 1)[0] if "@" in netloc else ""
        user = userinfo.split(":", 1)[0] if userinfo else ""
        if not user:
            user = "postgres"
        new_netloc = user + ":" + password + "@" + hostpart
        return urlunsplit((parts.scheme, new_netloc, parts.path, parts.query, parts.fragment))
    # key=value form
    if re.search(r"(^|\s)password\s*=", dsn):
        return re.sub(
            r"(^|\s)password\s*=\s*(?:'[^']*'|\S+)",
            lambda m: m.group(1) + "password=" + password,
            dsn,
        )
    return dsn.rstrip() + " password=" + password


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def write_project(project_dir, dsn, schema):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir()
    (models / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    description: A customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n",
        encoding="utf-8",
    )


def test_cs_gov_002_debug_json_log_never_contains_password(tmp_path, monkeypatch, capfd):
    base_dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not base_dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")

    dsn = dsn_with_password(base_dsn, SECRET)
    assert SECRET in dsn

    project_dir = tmp_path / "project"
    project_dir.mkdir()
    schema = "dmt_cs_gov_002_" + os.urandom(4).hex()
    write_project(project_dir, dsn, schema)
    monkeypatch.chdir(project_dir)

    capfd.readouterr()
    code = deploy_task.main(
        [
            "debug",
            "--log-format",
            "json",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    captured = capfd.readouterr()

    assert isinstance(code, int)

    output = captured.out + captured.err
    offending = [line for line in output.splitlines() if SECRET in line]
    assert offending == [], "password leaked in output lines: " + repr(offending)
    # `dmt debug` creates no schema, so there is nothing to drop afterwards.