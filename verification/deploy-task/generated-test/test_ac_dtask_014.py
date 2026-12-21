# hotdocs-criterion: sha256:6fb2b327ffa8c770b94617231dcc7112b0663ceffc0ab9dbd3a679c8038a12b3
"""AC-DTASK-014: dmt test prints per-test lines and a summary, writes
run_results.json and returns 1 on a failing run, else 0 (R-DTASK-006)."""

import json
from pathlib import Path

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


TEST_PREFIXES = ("PASS ", "FAIL ", "ERROR ")


def _test_lines(out):
    return [line.strip() for line in out.splitlines() if line.strip().startswith(TEST_PREFIXES)]


def _lines(out):
    return [line.strip() for line in out.splitlines()]


def _read_run_results(project_dir):
    path = Path(project_dir) / "target" / "run_results.json"
    assert path.is_file(), "run_results.json was not written"
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _build_project(tmp_path):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(tmp_path / "dev.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project_dir / "models"
    models.mkdir()
    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "        nullable: false\n"
        + "    foreign_keys:\n"
        + "      - columns: [customer_id]\n"
        + "        references: ref('customer')\n"
        + "        enforcement: test\n"
    )
    (models / "shop.yml").write_text(model, encoding="utf-8")
    return project_dir, db_path


def test_ac_dtask_014_test_all_and_select(tmp_path, monkeypatch, capsys):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir, db_path = _build_project(tmp_path)
    d = str(project_dir)

    # Given: the applied project with an orphan orders row.
    rc = deploy_task.main(["apply", "--project-dir", d])
    applied_out = capsys.readouterr()
    assert rc == 0, applied_out.out + applied_out.err

    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.orders (order_id, customer_id) VALUES (1, 99)")
    finally:
        con.close()

    # First: plain `dmt test`.
    rc1 = deploy_task.main(["test", "--project-dir", d])
    out1 = capsys.readouterr().out
    tests1 = _test_lines(out1)
    assert len(tests1) == 1, out1
    assert tests1[0].startswith("FAIL "), out1
    assert tests1[0].endswith("(1 violating rows)"), out1
    assert "Tests: 0 passed, 1 failed, 0 errored" in _lines(out1), out1
    assert rc1 == 1
    rr1 = _read_run_results(d)
    assert rr1["command"] == "test"
    assert rr1["status"] == "fail"
    elapsed = rr1["elapsed_seconds"]
    assert isinstance(elapsed, (int, float)) and not isinstance(elapsed, bool)
    assert 0 <= elapsed <= 600

    # Second: with --all.
    rc2 = deploy_task.main(["test", "--project-dir", d, "--all"])
    out2 = capsys.readouterr().out
    lines2 = _lines(out2)
    assert rc2 == 1, out2
    assert "Tests: 5 passed, 1 failed, 0 errored" in lines2, out2
    assert "PASS not_null__customer__customer_id" in lines2, out2
    assert "PASS primary_key__orders__pk_orders" in lines2, out2
    tests2 = _test_lines(out2)
    assert len(tests2) == 6, out2
    assert len([t for t in tests2 if t.startswith("FAIL ")]) == 1, out2

    # Third: selecting only customer.
    rc3 = deploy_task.main(["test", "--project-dir", d, "-s", "customer"])
    out3 = capsys.readouterr().out
    assert rc3 == 0, out3
    assert "Tests: 0 passed, 0 failed, 0 errored" in _lines(out3), out3
    assert _test_lines(out3) == [], out3
    rr3 = _read_run_results(d)
    assert rr3["status"] == "pass"
    assert rr3["command"] == "test"