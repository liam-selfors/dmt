# hotdocs-criterion: sha256:9b271faab37f17b87d582f434d3a5fe410e3e0c1a29f7b58f58dc654180415e0
import os

import duckdb
import pytest

import deploy_task


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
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
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    return db_path


def _write_model(project_dir, values):
    rendered = "[" + ", ".join(values) + "]"
    _write(
        os.path.join(project_dir, "models", "ticket.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: ticket\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: kind\n"
        + "        type: string\n"
        + "        accepted_values: " + rendered + "\n",
    )


def _dmt(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code = deploy_task.main(argv)
    captured = capfd.readouterr()
    return code, captured.out + captured.err


def _execute(db_path, sql):
    con = duckdb.connect(database=db_path)
    try:
        con.execute(sql)
    finally:
        con.close()


def _rows(db_path):
    con = duckdb.connect(database=db_path)
    try:
        return [tuple(r) for r in con.execute(
            "SELECT id, kind FROM main.ticket ORDER BY id").fetchall()]
    finally:
        con.close()


def test_cs_safe_008_widen_then_narrow_accepted_values(tmp_path, capfd):
    project_dir = str(tmp_path)
    db_path = _write_project(project_dir)
    _write_model(project_dir, ["bug", "task"])

    code, out = _dmt(capfd, project_dir, "apply")
    assert code == 0, out

    _execute(db_path, "INSERT INTO main.ticket VALUES (1, 'bug')")
    _execute(db_path, "INSERT INTO main.ticket VALUES (2, 'task')")
    assert _rows(db_path) == [(1, "bug"), (2, "task")]

    # Widen accepted values: applies without --allow-destructive.
    _write_model(project_dir, ["bug", "task", "idea"])
    code, out = _dmt(capfd, project_dir, "apply")
    assert code == 0, out
    assert "Converged" in out, out
    assert _rows(db_path) == [(1, "bug"), (2, "task")]
    _execute(db_path, "INSERT INTO main.ticket VALUES (3, 'idea')")
    assert _rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]

    # Narrow accepted values: needs a rebuild, refused without --allow-destructive.
    _write_model(project_dir, ["bug", "idea"])
    code, out = _dmt(capfd, project_dir, "apply")
    assert code == 2, out
    lines = out.lower().splitlines()
    assert any("rebuild" in line and "ticket" in line for line in lines), out
    assert _rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]