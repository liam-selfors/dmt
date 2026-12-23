# hotdocs-criterion: sha256:6112ce081a8818ee4100d537b54a076eb2209522aeae2452a1e5caf4e877774e
"""CS-SAFE-002 (P-SAFE-MIGRATION): deleting a column is refused without
--allow-destructive (exit 2, column kept, destructive step named) and applied
with it (exit 0, column gone)."""

import os

import pytest

import deploy_task


def _columns(db_path, table):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        rows = con.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'main' AND table_name = ? ",
            [table],
        ).fetchall()
    finally:
        con.close()
    return [str(r[0]).lower() for r in rows]


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _model(with_email):
    lines = [
        "version: 1",
        "entities:",
        "  - name: customer",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
    ]
    if with_email:
        lines += [
            "      - name: email",
            "        type: string(320)",
        ]
    lines += [
        "      - name: full_name",
        "        type: string",
        "  - name: orders",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: customer_id",
        "        type: bigint",
        "      - name: amount",
        "        type: \"decimal(12,2)\"",
    ]
    return "\n".join(lines) + "\n"


def _make_project(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "models").mkdir()
    project_dir = str(project.resolve())
    db_path = os.path.join(project_dir, "dev.duckdb")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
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
    _write(os.path.join(project_dir, "models", "shop.yml"), _model(True))
    return project_dir, db_path


def _run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = ["apply"] + list(args) + [
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ]
    code = deploy_task.main(argv)
    out = capfd.readouterr()
    return code, (out.out or "") + (out.err or "")


def test_cs_safe_002_drop_column_refused_without_allow_destructive(tmp_path, capfd):
    pytest.importorskip("duckdb")
    project_dir, db_path = _make_project(tmp_path)

    # Given: the applied project (CS-SAFE-001's setup).
    code, output = _run(capfd, project_dir)
    assert code == 0, output
    assert "email" in _columns(db_path, "customer")

    # ... after customer.email is deleted from the model file.
    _write(os.path.join(project_dir, "models", "shop.yml"), _model(False))

    # When: dmt apply without --allow-destructive.
    code, output = _run(capfd, project_dir)

    # Then: exits 2, the warehouse still has customer.email,
    # and the output names the destructive step.
    assert code == 2, output
    assert "email" in _columns(db_path, "customer")
    lowered = output.lower()
    assert "email" in lowered, output
    assert "customer" in lowered, output
    assert "drop" in lowered, output

    # And with --allow-destructive: exits 0 and the column is gone.
    code, output = _run(capfd, project_dir, "--allow-destructive")
    assert code == 0, output
    cols = _columns(db_path, "customer")
    assert "email" not in cols
    assert "id" in cols and "full_name" in cols