# hotdocs-criterion: sha256:6f87de70ed71d4c39ac8b7e21556370710e8572348e28062c36f757893b15f41
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    db_path = str(tmp_path / "dev.duckdb")
    _write(
        str(project_dir / "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        str(project_dir / "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(
        str(project_dir / "models" / "customer.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: customer_name\n"
        + "        type: string(100)\n",
    )
    return str(project_dir), db_path


def _run_results(project_dir):
    with open(os.path.join(project_dir, "target", "run_results.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_ac_dtask_012_lock_refusal_break_lock_and_usage_errors(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)

    project_dir, db_path = _make_project(tmp_path)

    # Given: the project applied once.
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 0, out.err

    # And a foreign lock row inserted.
    con = duckdb.connect(db_path)
    try:
        con.execute(
            "INSERT INTO main.dmt_deploy_lock (lock_name, invocation_id, holder, acquired_at) "
            "VALUES ('shop/dev', '00000000-0000-0000-0000-000000000000', 'someone@host', "
            "TIMESTAMP '2020-01-01')"
        )
    finally:
        con.close()

    # First apply: refused by the held lock.
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    out = capsys.readouterr()
    assert rc == 2, out.err
    assert "someone@host" in out.err
    results = _run_results(project_dir)
    assert field(results, "command") == "apply"
    assert field(results, "status") == "refused"

    # Second apply with --break-lock: succeeds.
    rc = deploy_task.main(["apply", "--project-dir", project_dir, "--break-lock"])
    out = capsys.readouterr()
    assert rc == 0, out.err
    results = _run_results(project_dir)
    assert field(results, "command") == "apply"
    assert field(results, "status") == "success"

    # Plans with an invalid selector and an abbreviated flag: usage/config errors.
    rc = deploy_task.main(["plan", "--project-dir", project_dir, "-s", "colour:red"])
    capsys.readouterr()
    assert rc == 3

    rc = deploy_task.main(["plan", "--project-dir", project_dir, "--offl"])
    capsys.readouterr()
    assert rc == 3