# hotdocs-criterion: sha256:8ee911b96e1565b20e5e07520c002f0a2cd92c08c0f31a019af76da6c468e5e1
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
    os.makedirs(project_dir)
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n"
        "config-version: 1\n"
        "profile: shop\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + json.dumps(db_path) + "\n"
        "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "customer.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_name\n"
        "        type: string(100)\n",
    )
    return project_dir, db_path


def _read_run_results(project_dir):
    path = os.path.join(project_dir, "target", "run_results.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def test_ac_dtask_012_lock_held_break_lock_and_usage_errors(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir, db_path = _make_project(str(tmp_path))

    # Given: the project applied once.
    rc0 = deploy_task.main(["apply", "--project-dir", project_dir])
    setup_out = capsys.readouterr()
    assert rc0 == 0, setup_out.err

    # And a stale lock row held by someone else.
    con = duckdb.connect(database=db_path)
    try:
        con.execute(
            "INSERT INTO main.dmt_deploy_lock (lock_name, invocation_id, holder, acquired_at) "
            "VALUES ('shop/dev', '00000000-0000-0000-0000-000000000000', 'someone@host', "
            "TIMESTAMP '2020-01-01')"
        )
    finally:
        con.close()

    # First apply: refused by the held lock.
    rc1 = deploy_task.main(["apply", "--project-dir", project_dir])
    out1 = capsys.readouterr()
    assert rc1 == 2
    assert "someone@host" in out1.err
    rr1 = _read_run_results(project_dir)
    assert rr1["command"] == "apply"
    assert rr1["status"] == "refused"

    # Second apply with --break-lock: succeeds.
    rc2 = deploy_task.main(["apply", "--project-dir", project_dir, "--break-lock"])
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.err
    rr2 = _read_run_results(project_dir)
    assert rr2["command"] == "apply"
    assert rr2["status"] == "success"

    # Unknown selector method: SelectorError -> 3.
    rc3 = deploy_task.main(["plan", "--project-dir", project_dir, "-s", "colour:red"])
    capsys.readouterr()
    assert rc3 == 3

    # Abbreviated flag is unknown (no prefix matching) -> 3.
    rc4 = deploy_task.main(["plan", "--project-dir", project_dir, "--offl"])
    capsys.readouterr()
    assert rc4 == 3