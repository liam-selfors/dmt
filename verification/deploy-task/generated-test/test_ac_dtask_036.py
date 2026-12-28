# hotdocs-criterion: sha256:8fd2ef1fd3b0f29f83dd389fae199d76a1109a08142ad6c1b6a6389210ce2808
"""AC-DTASK-036: a project with no entities is refused by plan and apply (R-DTASK-021)."""

import os

import pytest

import deploy_task


EXPECTED_LINE = (
    "error: the project has no entities to plan. To start from an existing "
    "database, run dmt import warehouse --schema core --out models; "
    "otherwise add a model file"
)

ARTIFACTS = ("plan.json", "plan.sql", "run_results.json")


PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: postgres\n"
    "      host: 127.0.0.1\n"
    "      port: 1\n"
    "      user: dmt\n"
    "      password: dmt\n"
    "      dbname: dmt\n"
    "      schema: core\n"
    "      connect_retries: 0\n"
)

CUSTOMER_DISABLED = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    enabled: false\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
)

CUSTOMER_ENABLED = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
)


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    proj = tmp_path / "shop"
    proj.mkdir()
    (proj / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (proj / "models").mkdir()
    (proj / "profiles.yml").write_text(PROFILES_YML)
    return proj


def _assert_no_artifacts(proj):
    target = proj / "target"
    for name in ARTIFACTS:
        assert not (target / name).exists(), name + " must not be written"


def _assert_refused(rc, out, err):
    assert rc == 1, (rc, out, err)
    lines = [line.rstrip("\r") for line in err.splitlines()]
    assert EXPECTED_LINE in lines, err
    assert "dmt plan for" not in out, out
    assert "No changes." not in out, out


def test_no_entities_refused_before_connecting(project, capsys):
    d = str(project)
    invocations = [
        ["plan", "--project-dir", d],
        ["plan", "--project-dir", d, "--offline"],
        ["plan", "--project-dir", d, "--detailed-exitcode"],
        ["apply", "--project-dir", d],
    ]
    for argv in invocations:
        capsys.readouterr()
        rc = deploy_task.main(argv)
        captured = capsys.readouterr()
        _assert_refused(rc, captured.out, captured.err)
        _assert_no_artifacts(project)

    # A disabled entity is not in the manifest, so it does not count.
    (project / "models" / "customer.yml").write_text(CUSTOMER_DISABLED)
    capsys.readouterr()
    rc = deploy_task.main(["plan", "--project-dir", d])
    captured = capsys.readouterr()
    _assert_refused(rc, captured.out, captured.err)
    _assert_no_artifacts(project)

    # Once enabled, the project has an entity and an offline plan succeeds.
    (project / "models" / "customer.yml").write_text(CUSTOMER_ENABLED)
    capsys.readouterr()
    rc = deploy_task.main(["plan", "--project-dir", d, "--offline"])
    captured = capsys.readouterr()
    assert rc == 0, (rc, captured.out, captured.err)
    assert EXPECTED_LINE not in captured.err