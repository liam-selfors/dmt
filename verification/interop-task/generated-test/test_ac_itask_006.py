# hotdocs-criterion: sha256:f6df1ee4271b5cdf804441bc779ede2ea77b9fddb92530db71602301c8cfd8f9
"""AC-ITASK-006: `dmt import warehouse` writes model files with --fold-case and
--no-constraint-names, and returns 4 on a warehouse connection error."""

import json
import os
import re

import pytest

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _minimal_project(project_dir, name):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: " + name + "\n" + "config-version: 1\n",
    )


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def _has_name(text, value):
    pattern = r"name:\s*['\"]?" + re.escape(value) + r"['\"]?\s*$"
    return re.search(pattern, text, re.MULTILINE) is not None


def _entry_exists_exact(directory, name):
    # Exact-case check, safe on case-insensitive filesystems.
    return os.path.isdir(directory) and name in os.listdir(directory)


def test_import_warehouse_fold_case_and_connection_error(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")

    # --- duckdb project "shop" ---
    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    _minimal_project(project_dir, "shop")

    db_path = str(tmp_path / "warehouse.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute(
            'CREATE TABLE main."Customer" ("Id" BIGINT, '
            'CONSTRAINT pk_cust PRIMARY KEY ("Id"))'
        )
    finally:
        con.close()

    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
        + "      threads: 1\n",
    )

    # --- first run: defaults (duckdb preserves case) ---
    rc1 = interop_task.main(
        [
            "import", "warehouse",
            "--project-dir", project_dir,
            "--profiles-dir", project_dir,
            "--schema", "main",
            "--out", "m1",
        ]
    )
    out1 = capsys.readouterr()
    assert rc1 == 0, out1.err

    m1_schema_dir = os.path.join(project_dir, "m1", "main")
    assert _entry_exists_exact(m1_schema_dir, "Customer.yml"), os.listdir(m1_schema_dir) if os.path.isdir(m1_schema_dir) else None
    text1 = _read(os.path.join(m1_schema_dir, "Customer.yml"))
    assert _has_name(text1, "Customer"), text1
    assert _has_name(text1, "Id"), text1

    # --- second run: lower-case folding, no constraint names ---
    rc2 = interop_task.main(
        [
            "import", "warehouse",
            "--project-dir", project_dir,
            "--profiles-dir", project_dir,
            "--schema", "main",
            "--out", "m2",
            "--fold-case", "lower",
            "--no-constraint-names",
        ]
    )
    out2 = capsys.readouterr()
    assert rc2 == 0, out2.err

    m2_schema_dir = os.path.join(project_dir, "m2", "main")
    assert _entry_exists_exact(m2_schema_dir, "customer.yml"), os.listdir(m2_schema_dir) if os.path.isdir(m2_schema_dir) else None
    text2 = _read(os.path.join(m2_schema_dir, "customer.yml"))
    assert _has_name(text2, "customer"), text2
    assert _has_name(text2, "id"), text2
    assert not _has_name(text2, "Customer"), text2
    assert not _has_name(text2, "Id"), text2

    # --- third run: unreachable postgres target ---
    pg_dir = str(tmp_path / "pgshop")
    os.makedirs(pg_dir)
    _minimal_project(pg_dir, "shop")
    _write(
        os.path.join(pg_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: postgres\n"
        + "      host: " + json.dumps("127.0.0.1") + "\n"
        + "      port: 1\n"
        + "      user: " + json.dumps("dmt") + "\n"
        + "      password: " + json.dumps("dmt") + "\n"
        + "      dbname: " + json.dumps("dmt") + "\n"
        + "      schema: public\n"
        + "      threads: 1\n"
        + "      connect_timeout: 5\n"
        + "      connect_retries: 0\n",
    )

    capsys.readouterr()
    rc3 = interop_task.main(
        [
            "import", "warehouse",
            "--project-dir", pg_dir,
            "--profiles-dir", pg_dir,
            "--schema", "main",
            "--out", "m3",
        ]
    )
    out3 = capsys.readouterr()
    assert rc3 == 4, (out3.out, out3.err)
    assert out3.err.strip() != ""