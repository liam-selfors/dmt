# hotdocs-criterion: sha256:3692cc91687112bb02af2f7ef4ee38d01801f12ba1fefa9a3f31ae664b4f3768
import os

import pytest

import compile_task
import deploy_task
import dmt_cli
import dmt_logging
import model_linter


PASSWORD = "s3cr3t-Value-91"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def make_project(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    # A postgres target whose password is PASSWORD. It points at an
    # unreachable local port so the scenario does not need a live server:
    # the password must be kept out of the output whether or not the
    # connection succeeds.
    dsn = (
        "postgresql://dmt_user:" + PASSWORD
        + "@127.0.0.1:1/dmt_db?connect_timeout=2"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + repr(dsn) + "\n"
        "      schema: " + repr("dmt_gov_002") + "\n"
    )
    write(project / "profiles.yml", profiles)
    model = (
        "version: 1\n"
        "entities:\n"
        "  - name: customers\n"
        "    description: " + repr("Customers") + "\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
    )
    write(project / "models" / "customers.yml", model)
    return project


@pytest.fixture(autouse=True)
def _reset_logging():
    dmt_logging.reset()
    yield
    dmt_logging.reset()


def test_cs_gov_002_debug_json_logs_never_contain_password(tmp_path, capfd):
    project = make_project(tmp_path)

    code = deploy_task.main(
        [
            "debug",
            "--log-format",
            "json",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )

    out, err = capfd.readouterr()
    assert isinstance(code, int)

    output = out + err
    for line in output.splitlines():
        assert PASSWORD not in line, "password leaked in output line: " + repr(line)
    assert PASSWORD not in output