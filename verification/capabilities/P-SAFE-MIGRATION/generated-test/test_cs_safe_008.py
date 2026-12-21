# hotdocs-criterion: sha256:ee3d4600297cc8fa5fdf054f72d075d894f836e38b00834b3121d7fc0250cfd7
"""CS-SAFE-008: widening accepted_values applies safely; narrowing them is a
destructive rebuild that is refused without --allow-destructive."""

import os

import pytest

import deploy_task

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _write_project(project_dir):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    return db_path


def _write_model(project_dir, accepted_values):
    values = "[" + ", ".join(accepted_values) + "]"
    _write(
        os.path.join(project_dir, "models", "ticket.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: ticket\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: kind\n"
        "        type: string\n"
        "        accepted_values: " + values + "\n",
    )


def _run(capfd, project_dir, verb, *args):
    capfd.readouterr()
    argv = [verb] + list(args) + [
        "--project-dir",
        project_dir,
        "--profiles-dir",
        project_dir,
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + err


def _rows(db_path):
    con = duckdb.connect(db_path)
    try:
        return [tuple(r) for r in con.execute(
            "SELECT id, kind FROM main.ticket ORDER BY id"
        ).fetchall()]
    finally:
        con.close()


def _insert(db_path, row_id, kind):
    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.ticket VALUES (?, ?)", [row_id, kind])
    finally:
        con.close()


def test_cs_safe_008_widen_then_narrow_accepted_values(tmp_path, capfd):
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    db_path = _write_project(project_dir)

    # Given: ticket with accepted_values [bug, task], applied, two rows inserted.
    _write_model(project_dir, ["bug", "task"])
    code, output = _run(capfd, project_dir, "apply")
    assert code == 0, output

    _insert(db_path, 1, "bug")
    _insert(db_path, 2, "task")
    assert _rows(db_path) == [(1, "bug"), (2, "task")]

    # When: accepted_values widen to [bug, task, idea] and apply runs.
    _write_model(project_dir, ["bug", "task", "idea"])
    code, output = _run(capfd, project_dir, "apply")

    # Then: exits 0, Converged, rows kept, 'idea' can be inserted.
    assert code == 0, output
    assert "Converged" in output, output
    assert _rows(db_path) == [(1, "bug"), (2, "task")]
    _insert(db_path, 3, "idea")
    assert _rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]

    # When: accepted_values narrow to [bug, idea] and apply runs again.
    _write_model(project_dir, ["bug", "idea"])
    code, output = _run(capfd, project_dir, "apply")

    # Then: exits 2, output names the rebuild of ticket, all rows kept.
    assert code == 2, output
    lines = output.splitlines()
    assert any(
        "rebuild" in line.lower() and "ticket" in line for line in lines
    ), output
    assert _rows(db_path) == [(1, "bug"), (2, "task"), (3, "idea")]