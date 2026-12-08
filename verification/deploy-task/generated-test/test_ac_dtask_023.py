# hotdocs-criterion: sha256:aea10c0b036610ebdcd94899ee957e10ad775ddbb33dc47b0c2f64bcd7e5c9b1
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
    "        - {id: 1, email: \"a@x\"}\n"
    "    expect: accepted\n"
)

FIXTURE_ORPHAN = (
    "  - name: orphan\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 1, customer_id: 99}\n"
    "    expect: caught\n"
)

FIXTURE_DUP_CUSTOMER = (
    "  - name: dup_customer\n"
    "    setup: [one_customer]\n"
    "    insert:\n"
    "      customer:\n"
    "        - {id: 1, email: \"b@x\"}\n"
    "    expect: rejected\n"
)

FIXTURE_NO_CUSTOMER = (
    "  - name: no_customer\n"
    "    insert:\n"
    "      orders:\n"
    "        - {id: 2, customer_id: null}\n"
    "    expect: caught\n"
)

BAD_YML = (
    "version: 1\n"
    "fixtures:\n"
    "  - name: x\n"
    "    insert:\n"
    "      nowhere:\n"
    "        - {id: 1}\n"
    "    expect: caught\n"
)


def build_project(root, monkeypatch, *, with_no_customer=True, with_fixtures=True, with_bad=False):
    project = root / "shop"
    project.mkdir(parents=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(project / "shop.duckdb")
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
    if with_fixtures:
        (project / "fixtures").mkdir()
        body = "version: 1\nfixtures:\n" + FIXTURE_ONE_CUSTOMER + FIXTURE_ORPHAN + FIXTURE_DUP_CUSTOMER
        if with_no_customer:
            body = body + FIXTURE_NO_CUSTOMER
        (project / "fixtures" / "f.yml").write_text(body)
        if with_bad:
            (project / "fixtures" / "bad.yml").write_text(BAD_YML)

    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(str(project))

    rc = deploy_task.main(["apply", "--project-dir", str(project)])
    assert rc == 0
    return project, db_path


def run_fixtures_cmd(project, capsys):
    capsys.readouterr()
    rc = deploy_task.main(["test", "--project-dir", str(project), "--fixtures"])
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_fixtures_full_run_reports_and_fails(tmp_path, monkeypatch, capsys):
    project, db_path = build_project(tmp_path, monkeypatch)
    rc, out, err = run_fixtures_cmd(project, capsys)

    assert rc == 1, (out, err)
    lines = out.splitlines()
    assert "PASS one_customer (accepted)" in out
    assert any(line.startswith("PASS orphan (caught by ") for line in lines), out
    assert any(line.startswith("PASS dup_customer (rejected: ") for line in lines), out
    assert "FAIL no_customer: accepted and not caught" in out
    assert "Fixtures: 3 passed, 1 failed, 0 errored" in out

    rr_path = project / "target" / "run_results.json"
    assert rr_path.is_file()
    rr = json.loads(rr_path.read_text())
    assert rr["command"] == "test"
    assert rr["status"] == "fail"
    assert len(rr["results"]) == 4

    import duckdb

    con = duckdb.connect(database=db_path, read_only=True)
    try:
        customers = con.execute("SELECT COUNT(*) FROM main.customer").fetchall()[0][0]
        orders = con.execute("SELECT COUNT(*) FROM main.orders").fetchall()[0][0]
    finally:
        con.close()
    assert customers == 0
    assert orders == 0


def test_fixtures_all_pass_returns_zero(tmp_path, monkeypatch, capsys):
    project, _ = build_project(tmp_path, monkeypatch, with_no_customer=False)
    rc, out, err = run_fixtures_cmd(project, capsys)

    assert rc == 0, (out, err)
    assert "Fixtures: 3 passed, 0 failed, 0 errored" in out


def test_fixture_error_unknown_entity(tmp_path, monkeypatch, capsys):
    project, _ = build_project(tmp_path, monkeypatch, with_bad=True)
    rc, out, err = run_fixtures_cmd(project, capsys)

    assert rc == 1, (out, err)
    assert "fixtures/bad.yml: x: unknown entity nowhere" in err


def test_no_fixtures_directory(tmp_path, monkeypatch, capsys):
    project, _ = build_project(tmp_path, monkeypatch, with_fixtures=False)
    assert not os.path.exists(str(project / "fixtures"))
    rc, out, err = run_fixtures_cmd(project, capsys)

    assert rc == 0, (out, err)
    assert "No fixtures found." in out