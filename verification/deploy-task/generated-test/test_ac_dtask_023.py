# hotdocs-criterion: sha256:9d4af12d00761932b820ca3e5f82c78c382467eedd622329b42f568c8258bf4a
import json
import os

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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

FIXTURE_ONE_CUSTOMER = (
    "  - name: one_customer\n"
    "    insert:\n"
    "      customer:\n"
    "        - id: 1\n"
    "          email: 'a@x'\n"
    "    expect: accepted\n"
)

FIXTURE_ORPHAN = (
    "  - name: orphan\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - id: 1\n"
    "          customer_id: 99\n"
    "    expect: caught\n"
)

FIXTURE_DUP = (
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


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)


def make_project(root, capsys, fixtures_text=None, extra_files=None):
    project = root / "shop"
    project.mkdir()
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
    if fixtures_text is not None:
        (project / "fixtures").mkdir()
        (project / "fixtures" / "f.yml").write_text(fixtures_text)
    for rel, text in (extra_files or {}).items():
        p = project / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    rc = deploy_task.main(["apply", "--project-dir", str(project)])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    return project, db_path


def all_fixtures():
    return (
        "version: 1\n"
        "fixtures:\n"
        + FIXTURE_ONE_CUSTOMER
        + FIXTURE_ORPHAN
        + FIXTURE_DUP
        + FIXTURE_NO_CUSTOMER
    )


def three_fixtures():
    return (
        "version: 1\n"
        "fixtures:\n"
        + FIXTURE_ONE_CUSTOMER
        + FIXTURE_ORPHAN
        + FIXTURE_DUP
    )


def run_fixtures_cmd(project):
    return deploy_task.main(["test", "--project-dir", str(project), "--fixtures"])


def test_fixtures_full_run_reports_and_leaves_tables_empty(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project, db_path = make_project(tmp_path, capsys, all_fixtures())

    rc = run_fixtures_cmd(project)
    out = capsys.readouterr()
    stdout = out.out
    lines = stdout.splitlines()

    assert rc == 1, stdout + out.err
    assert "PASS one_customer (accepted)" in stdout
    assert any(line.startswith("PASS orphan (caught by ") for line in lines), stdout
    assert any(line.startswith("PASS dup_customer (rejected: ") for line in lines), stdout
    assert "FAIL no_customer: accepted and not caught" in stdout
    assert "Fixtures: 3 passed, 1 failed, 0 errored" in stdout

    rr_path = project / "target" / "run_results.json"
    assert rr_path.is_file()
    rr = json.loads(rr_path.read_text())
    assert rr["command"] == "test"
    assert rr["status"] == "fail"
    assert len(rr["results"]) == 4

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        assert con.execute("SELECT COUNT(*) FROM main.customer").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM main.orders").fetchone()[0] == 0
    finally:
        con.close()


def test_fixtures_all_pass_returns_zero(tmp_path, capsys):
    project, _ = make_project(tmp_path, capsys, three_fixtures())

    rc = run_fixtures_cmd(project)
    out = capsys.readouterr()

    assert rc == 0, out.out + out.err
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in out.out


def test_fixture_with_unknown_entity_is_an_error(tmp_path, capsys):
    project, _ = make_project(
        tmp_path, capsys, all_fixtures(), extra_files={os.path.join("fixtures", "bad.yml"): BAD_YML}
    )

    rc = run_fixtures_cmd(project)
    out = capsys.readouterr()

    assert rc == 1, out.out + out.err
    assert "fixtures/bad.yml: x: unknown entity nowhere" in out.err


def test_no_fixtures_directory(tmp_path, capsys):
    project, _ = make_project(tmp_path, capsys, None)
    assert not (project / "fixtures").exists()

    rc = run_fixtures_cmd(project)
    out = capsys.readouterr()

    assert rc == 0, out.out + out.err
    assert "No fixtures found." in out.out