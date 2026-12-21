# hotdocs-criterion: sha256:6ba25916da3f6307e9873a51f2600e29c5e7367897004284e18bcde1d65659bd
"""AC-DTASK-012: a held deploy lock refuses apply (exit 2), --break-lock
releases it, and argument/selector errors return 3."""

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


def _make_project(root):
    project_dir = os.path.join(root, "proj")
    os.makedirs(project_dir, exist_ok=True)
    db_path = os.path.join(root, "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" "config-version: 1\n" "profile: shop\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: " + json.dumps(db_path) + "\n",
    )
    _write(
        os.path.join(project_dir, "models", "customer.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: integer\n"
        "        primary_key: true\n"
        "      - name: name\n"
        "        type: string\n",
    )
    return project_dir, db_path


def _read_run_results(project_dir):
    path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(path), "run_results.json was not written"
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def test_ac_dtask_012_lock_break_lock_and_usage_errors(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir, db_path = _make_project(str(tmp_path))

    # Given: the project applied once.
    rc0 = deploy_task.main(["apply", "--project-dir", project_dir])
    out0 = capsys.readouterr()
    assert rc0 == 0, "initial apply failed: " + out0.err

    # And a stale lock row held by someone else.
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "INSERT INTO main.dmt_deploy_lock (lock_name, invocation_id, holder, acquired_at) "
            "VALUES ('shop/dev', '00000000-0000-0000-0000-000000000000', "
            "'someone@host', TIMESTAMP '2020-01-01')"
        )
    finally:
        con.close()

    # When: apply without --break-lock.
    rc1 = deploy_task.main(["apply", "--project-dir", project_dir])
    out1 = capsys.readouterr()
    assert rc1 == 2
    assert "someone@host" in out1.err
    rr1 = _read_run_results(project_dir)
    assert field(rr1, "command") == "apply"
    assert field(rr1, "status") == "refused"

    # Apply with --break-lock.
    rc2 = deploy_task.main(["apply", "--project-dir", project_dir, "--break-lock"])
    out2 = capsys.readouterr()
    assert rc2 == 0, "apply --break-lock failed: " + out2.err
    rr2 = _read_run_results(project_dir)
    assert field(rr2, "command") == "apply"
    assert field(rr2, "status") == "success"

    # Unknown selector method.
    rc3 = deploy_task.main(["plan", "--project-dir", project_dir, "-s", "colour:red"])
    capsys.readouterr()
    assert rc3 == 3

    # Abbreviated flag is unknown (no prefix matching).
    rc4 = deploy_task.main(["plan", "--project-dir", project_dir, "--offl"])
    capsys.readouterr()
    assert rc4 == 3