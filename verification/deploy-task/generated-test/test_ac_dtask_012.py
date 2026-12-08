# hotdocs-criterion: sha256:42a59800004d768c405e5fee1d4e678223f5e033365758ab493d6bfcb5681118
"""AC-DTASK-012: a held deploy lock refuses apply (2), --break-lock releases it
(0), and an unknown selector method or an abbreviated flag is a usage error (3).
"""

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


def _make_project(project_dir):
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
        + "      schema: main\n"
        + "      path: " + json.dumps(db_path) + "\n",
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
        + "      - name: name\n"
        + "        type: string\n",
    )
    return db_path


def _run_results(project_dir):
    with open(os.path.join(project_dir, "target", "run_results.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_ac_dtask_012_lock_held_break_lock_and_usage_errors(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")

    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    db_path = _make_project(project_dir)

    # Precondition: the project applied once.
    rc0 = deploy_task.main(["apply", "--project-dir", project_dir])
    assert rc0 == 0, capsys.readouterr().err
    capsys.readouterr()

    # A stale lock held by someone else.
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
    assert rc1 == 2, out1.err
    assert "someone@host" in out1.err
    rr1 = _run_results(project_dir)
    assert rr1["command"] == "apply"
    assert rr1["status"] == "refused"

    # Second apply with --break-lock: succeeds.
    rc2 = deploy_task.main(["apply", "--project-dir", project_dir, "--break-lock"])
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.err
    rr2 = _run_results(project_dir)
    assert rr2["command"] == "apply"
    assert rr2["status"] == "success"

    # Unknown selector method: SelectorError -> 3.
    rc3 = deploy_task.main(["plan", "--project-dir", project_dir, "-s", "colour:red"])
    capsys.readouterr()
    assert rc3 == 3

    # Abbreviated flag is unknown (no prefix matching) -> 3.
    rc4 = deploy_task.main(["plan", "--project-dir", project_dir, "--offl"])
    out4 = capsys.readouterr()
    assert rc4 == 3
    assert out4.err != ""