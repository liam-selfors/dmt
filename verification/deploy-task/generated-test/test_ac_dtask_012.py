# hotdocs-criterion: sha256:c8dfc86c6ac1c523c2084a4e014b0ce4ed8f551601c98fa9e65478668231dd68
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
    project_dir = str(root)
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "customer.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: customer_name\n"
        + "        type: string(100)\n",
    )
    return project_dir, db_path


def _read_run_results(project_dir):
    path = os.path.join(project_dir, "target", "run_results.json")
    assert os.path.isfile(path), "run_results.json was not written"
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _remove_run_results(project_dir):
    path = os.path.join(project_dir, "target", "run_results.json")
    if os.path.exists(path):
        os.remove(path)


def test_ac_dtask_012_lock_held_then_break_lock_and_usage_errors(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    project_dir, db_path = _make_project(tmp_path / "proj")
    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given: the project applied once.
    rc = deploy_task.main(["apply"] + common)
    assert rc == 0, capsys.readouterr().err
    capsys.readouterr()

    # And a foreign lock row inserted.
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "INSERT INTO main.dmt_deploy_lock (lock_name, invocation_id, holder, acquired_at) "
            "VALUES ('shop/dev', '00000000-0000-0000-0000-000000000000', 'someone@host', "
            "TIMESTAMP '2020-01-01')"
        )
    finally:
        con.close()

    # When: first apply (lock held).
    _remove_run_results(project_dir)
    rc1 = deploy_task.main(["apply"] + common)
    err1 = capsys.readouterr().err
    assert rc1 == 2, err1
    assert "someone@host" in err1
    rr1 = _read_run_results(project_dir)
    assert field(rr1, "command") == "apply"
    assert field(rr1, "status") == "refused"

    # Second apply with --break-lock.
    _remove_run_results(project_dir)
    rc2 = deploy_task.main(["apply"] + common + ["--break-lock"])
    err2 = capsys.readouterr().err
    assert rc2 == 0, err2
    rr2 = _read_run_results(project_dir)
    assert field(rr2, "command") == "apply"
    assert field(rr2, "status") == "success"

    # Plans with an unknown selector method and an abbreviated flag.
    rc3 = deploy_task.main(["plan"] + common + ["-s", "colour:red"])
    capsys.readouterr()
    assert rc3 == 3

    rc4 = deploy_task.main(["plan"] + common + ["--offl"])
    capsys.readouterr()
    assert rc4 == 3