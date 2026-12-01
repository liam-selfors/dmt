# hotdocs-criterion: sha256:6073d9223702c82aa42aa8ba9dbcaa3167a3cac051fd370d1a817e02e1f47ea0
import json

import pytest

import deploy_task


def _make_project(tmp_path):
    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (project / "models").mkdir()
    db_path = str(tmp_path / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles, encoding="utf-8")
    return project


@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    project = _make_project(tmp_path)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project)
    return str(project)


def test_ac_dtask_001_plan_flag_forms_succeed(project_dir, capsys):
    rc1 = deploy_task.main(["plan", "--project-dir", project_dir, "--offline"])
    out1 = capsys.readouterr()
    assert rc1 == 0, "stdout=" + repr(out1.out) + " stderr=" + repr(out1.err)

    rc2 = deploy_task.main(["plan", "--project-dir=" + project_dir, "--offline"])
    out2 = capsys.readouterr()
    assert rc2 == 0, "stdout=" + repr(out2.out) + " stderr=" + repr(out2.err)


@pytest.mark.parametrize(
    "argv_builder",
    [
        lambda d: ["plan", "--target"],
        lambda d: ["plan", "--nope"],
        lambda d: ["launch"],
        lambda d: ["test", "--project-dir", d, "--sample-size", "0"],
    ],
    ids=["value-flag-without-value", "unknown-flag", "unknown-verb", "sample-size-zero"],
)
def test_ac_dtask_001_usage_errors_return_3(project_dir, capsys, argv_builder):
    argv = argv_builder(project_dir)
    rc = deploy_task.main(argv)
    captured = capsys.readouterr()
    assert rc == 3, "argv=" + repr(argv) + " stdout=" + repr(captured.out) + " stderr=" + repr(captured.err)