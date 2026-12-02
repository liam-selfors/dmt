# hotdocs-criterion: sha256:44d852d2f3baf9cfd93f4180453ffc482b6450fd299370efe415887724cc1310
"""AC-DTASK-023: `dmt test --fixtures` runs the project's constraint fixtures."""

import json
import os
from pathlib import Path

import pytest

import deploy_task


MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "        nullable: false\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('customer')\"\n"
)

FIXTURES_HEAD = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: one_customer\n"
    "    insert:\n"
    "      customer:\n"
    "        - id: 1\n"
    "          email: 'a@x'\n"
    "    expect: accepted\n"
    "  - name: orphan\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - id: 1\n"
    "          customer_id: 99\n"
    "    expect: caught\n"
    "  - name: dup_customer\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      customer:\n"
    "        - id: 1\n"
    "          email: 'b@x'\n"
    "    expect: rejected\n"
)

FIXTURE_NO_CUSTOMER = (
    "  - name: no_customer\n"
    "    insert:\n"
    "      orders:\n"
    "        - id: 2\n"
    "          customer_id: null\n"
    "    expect: caught\n"
)

BAD_YML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: x\n"
    "    insert:\n"
    "      nowhere:\n"
    "        - id: 1\n"
    "    expect: caught\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    for var in ("DMT_PROFILES_DIR", "DMT_TARGET"):
        monkeypatch.delenv(var, raising=False)


def make_project(root, capsys, *, fixtures="full", bad=False):
    project = Path(root) / "shop"
    project.mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project / "dev.duckdb")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "models").mkdir()
    (project / "models" / "shop.yml").write_text(MODEL_YML)

    rc = deploy_task.main(
        ["apply", "--project-dir", str(project), "--profiles-dir", str(project)]
    )
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    if fixtures is not None:
        fdir = project / "fixtures"
        fdir.mkdir()
        text = FIXTURES_HEAD
        if fixtures == "full":
            text = text + FIXTURE_NO_CUSTOMER
        (fdir / "f.yml").write_text(text)
        if bad:
            (fdir / "bad.yml").write_text(BAD_YML)
    return project, db_path


def run_fixtures_cmd(project, capsys):
    rc = deploy_task.main(
        [
            "test",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
            "--fixtures",
        ]
    )
    out = capsys.readouterr()
    return rc, out.out, out.err


def table_count(db_path, table):
    duckdb = pytest.importorskip("duckdb")
    con = duckdb.connect(database=db_path, read_only=True)
    try:
        return con.execute("SELECT COUNT(*) FROM main." + table).fetchall()[0][0]
    finally:
        con.close()


def test_fixture_run_with_one_failure(tmp_path, capsys):
    project, db_path = make_project(tmp_path, capsys, fixtures="full")

    rc, out, err = run_fixtures_cmd(project, capsys)

    assert rc == 1, out + err
    lines = out.splitlines()
    assert "PASS one_customer (accepted)" in out
    assert any(l.startswith("PASS orphan (caught by ") for l in lines), out
    assert any(l.startswith("PASS dup_customer (rejected: ") for l in lines), out
    assert "FAIL no_customer: accepted and not caught" in out
    assert "Fixtures: 3 passed, 1 failed, 0 errored" in out

    results_path = project / "target" / "run_results.json"
    assert results_path.is_file()
    data = json.loads(results_path.read_text())
    assert data["command"] == "test"
    assert data["status"] == "fail"
    assert len(data["results"]) == 4

    assert table_count(db_path, "customer") == 0
    assert table_count(db_path, "orders") == 0


def test_fixture_run_all_pass(tmp_path, capsys):
    project, _ = make_project(tmp_path, capsys, fixtures="without_no_customer")

    rc, out, err = run_fixtures_cmd(project, capsys)

    assert rc == 0, out + err
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in out


def test_fixture_error_unknown_entity(tmp_path, capsys):
    project, _ = make_project(tmp_path, capsys, fixtures="full", bad=True)

    rc, out, err = run_fixtures_cmd(project, capsys)

    assert rc == 1, out + err
    assert "fixtures/bad.yml: x: unknown entity nowhere" in err


def test_no_fixtures_directory(tmp_path, capsys):
    project, _ = make_project(tmp_path, capsys, fixtures=None)
    assert not os.path.exists(str(project / "fixtures"))

    rc, out, err = run_fixtures_cmd(project, capsys)

    assert rc == 0, out + err
    assert "No fixtures found." in out