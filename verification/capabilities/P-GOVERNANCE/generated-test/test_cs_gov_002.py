# hotdocs-criterion: sha256:5f4b15fbbdc20e6fe6d8bc56b1efb3c1eae4205b3260ba1b9900063775d40bc6
"""CS-GOV-002: a postgres target's password never appears in the output of
"dmt debug --log-format json".

Given a postgres target whose password is "s3cr3t-Value-91"
When "dmt debug --log-format json" runs
Then no line of its output contains "s3cr3t-Value-91"

The target points at a closed local port, so no live database is needed:
the password has to stay out of the output whether the connection
succeeds or fails, and whether or not the configuration is accepted.
"""

import pytest

import compile_task
import deploy_task
import dmt_cli
import dmt_logging
import model_linter


PASSWORD = "s3cr3t-Value-91"


def _write(path, text):
    path.write_text(text, encoding="utf-8")


def _project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    models = project / "models"
    models.mkdir()
    _write(
        models / "core.yml",
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    description: A customer of the shop\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string\n",
    )
    return project


def _dsn_output():
    dsn = "postgresql://dmt_user:" + PASSWORD + "@127.0.0.1:1/shop?connect_timeout=2"
    return (
        "      type: postgres\n"
        + "      dsn: " + '"' + dsn + '"' + "\n"
        + "      schema: dmt_cs_gov_002\n"
    )


def _keys_output():
    return (
        "      type: postgres\n"
        + "      host: 127.0.0.1\n"
        + "      port: 1\n"
        + "      user: dmt_user\n"
        + "      password: " + '"' + PASSWORD + '"' + "\n"
        + "      dbname: shop\n"
        + "      connect_timeout: 2\n"
        + "      schema: dmt_cs_gov_002\n"
    )


@pytest.fixture(autouse=True)
def _clean_logging(monkeypatch):
    for name in ("DMT_TARGET", "DMT_PROFILES_DIR", "PGPASSWORD"):
        monkeypatch.delenv(name, raising=False)
    dmt_logging.reset()
    yield
    dmt_logging.reset()


@pytest.mark.parametrize("output_builder", [_dsn_output, _keys_output], ids=["dsn", "keys"])
def test_debug_json_output_never_contains_password(tmp_path, capfd, output_builder):
    project = _project(tmp_path)
    _write(
        project / "profiles.yml",
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + output_builder(),
    )

    argv = [
        "debug",
        "--log-format",
        "json",
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(project),
    ]
    code = deploy_task.main(argv)

    captured = capfd.readouterr()
    output = captured.out + captured.err

    assert isinstance(code, int)
    leaking = [line for line in output.splitlines() if PASSWORD in line]
    assert leaking == [], "password leaked in output lines: " + repr(leaking)