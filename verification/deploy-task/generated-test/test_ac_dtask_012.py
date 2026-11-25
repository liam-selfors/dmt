# hotdocs-criterion: sha256:46d8ae5a4a05a56081f9f0b42e1b44d56c54baa45d734a0ce3172ece238fbaa4
import json
import os

import duckdb

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project_dir = str(root / "proj")
    os.makedirs(project_dir, exist_ok=True)
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n" + "profile: shop\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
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


def _run_results(project_dir):
    with open(os.path.join(project_dir, "target", "run_results.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_lock_refusal_break_lock_and_usage_errors(tmp_path, capsys):
    project_dir, db_path = _make_project(tmp_path)
    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]

    # Given: the project applied once
    rc0 = deploy_task.main(["apply"] + common)
    assert rc0 == 0
    capsys.readouterr()

    # and a foreign lock row inserted
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "INSERT INTO main.dmt_deploy_lock (lock_name, invocation_id, holder, acquired_at) "
            "VALUES ('shop/dev', '00000000-0000-0000-0000-000000000000', 'someone@host', "
            "TIMESTAMP '2020-01-01')"
        )
    finally:
        con.close()

    # When: apply without --break-lock
    rc1 = deploy_task.main(["apply"] + common)
    captured = capsys.readouterr()
    assert rc1 == 2
    assert "someone@host" in captured.err
    rr1 = _run_results(project_dir)
    assert rr1["command"] == "apply"
    assert rr1["status"] == "refused"

    # apply with --break-lock
    rc2 = deploy_task.main(["apply"] + common + ["--break-lock"])
    capsys.readouterr()
    assert rc2 == 0
    rr2 = _run_results(project_dir)
    assert rr2["command"] == "apply"
    assert rr2["status"] == "success"

    # plan with an unknown selector method
    rc3 = deploy_task.main(["plan"] + common + ["-s", "colour:red"])
    capsys.readouterr()
    assert rc3 == 3

    # plan with an unknown (abbreviated) flag
    rc4 = deploy_task.main(["plan"] + common + ["--offl"])
    capsys.readouterr()
    assert rc4 == 3