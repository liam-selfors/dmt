# hotdocs-criterion: sha256:b00f51087c30f4260773cf22ab2c41b7bf7d02f7e6e8e15e4e89a25bc8b30011
import json
import os
import uuid
from decimal import Decimal

import pytest

import compile_task  # noqa: F401  (component under test is importable)
import dmt_cli


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _run(argv, capsys):
    capsys.readouterr()
    try:
        code = dmt_cli.main(argv)
    except SystemExit as exc:  # tolerate argparse-style exits
        code = exc.code
    captured = capsys.readouterr()
    if code is None:
        code = 0
    return code, captured.out, captured.err


def _pg_connect(dsn):
    try:
        import psycopg  # type: ignore

        conn = psycopg.connect(dsn)
        conn.autocommit = True
        return conn
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore

        conn = psycopg2.connect(dsn)
        conn.autocommit = True
        return conn
    except ImportError:
        pytest.skip("no PostgreSQL client library (psycopg or psycopg2) installed")


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _write_project(project_dir, adapter, output_lines, token_sql):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\n" + "config-version: 1\n")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: " + adapter + "\n"
    )
    for line in output_lines:
        profiles += "      " + line + "\n"
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(profiles)
    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: item\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: qty\n"
        + "        type: integer\n"
        + "        default: 0\n"
        + "      - name: rate\n"
        + "        type: decimal(5,2)\n"
        + "        default: 0.10\n"
        + "      - name: active\n"
        + "        type: boolean\n"
        + "        default: false\n"
        + "      - name: token\n"
        + "        type: uuid\n"
        + "        default: {sql: " + json.dumps(token_sql) + "}\n"
    )
    with open(os.path.join(project_dir, "models", "item.yml"), "w") as f:
        f.write(model)


def _apply_and_plan(project_dir, capsys):
    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]
    apply_code, apply_out, apply_err = _run(["apply"] + common, capsys)
    plan_code, plan_out, plan_err = _run(
        ["plan"] + common + ["--detailed-exitcode"], capsys
    )
    return (apply_code, apply_out + apply_err), (plan_code, plan_out + plan_err)


def _assert_row(row):
    qty, rate, active, token = row
    assert qty == 0
    assert Decimal(str(rate)) == Decimal("0.10")
    assert active is False or active == False  # noqa: E712
    assert active is not None
    assert token is not None


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_mac_003_unquoted_defaults_converge(adapter, tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(tmp_path)
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)

    if adapter == "duckdb":
        try:
            import duckdb  # type: ignore
        except ImportError:
            pytest.skip("duckdb not installed")
        db_path = str(tmp_path / "shop.duckdb")
        _write_project(
            project_dir,
            "duckdb",
            ["path: " + json.dumps(db_path), "schema: main"],
            "uuid()",
        )
        (apply_code, apply_text), (plan_code, plan_text) = _apply_and_plan(
            project_dir, capsys
        )
        assert apply_code == 0, apply_text
        assert "Converged: a fresh plan has no changes." in apply_text, apply_text
        assert plan_code == 0, plan_text

        con = duckdb.connect(db_path)
        try:
            con.execute("insert into main.item (id) values (1)")
            row = con.execute(
                "select qty, rate, active, token from main.item where id = 1"
            ).fetchone()
        finally:
            con.close()
        _assert_row(row)
        return

    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    conn = _pg_connect(dsn)
    schema = "dmt_mac003_" + uuid.uuid4().hex[:12]
    try:
        _write_project(
            project_dir,
            "postgres",
            [
                "dsn: \"{{ env_var('DMT_TEST_POSTGRES_DSN') }}\"",
                "schema: " + json.dumps(schema),
            ],
            "gen_random_uuid()",
        )
        (apply_code, apply_text), (plan_code, plan_text) = _apply_and_plan(
            project_dir, capsys
        )
        assert apply_code == 0, apply_text
        assert "Converged: a fresh plan has no changes." in apply_text, apply_text
        assert plan_code == 0, plan_text

        cur = conn.cursor()
        try:
            table = _quote_ident(schema) + ".item"
            cur.execute("insert into " + table + " (id) values (1)")
            cur.execute("select qty, rate, active, token from " + table + " where id = 1")
            row = cur.fetchone()
        finally:
            cur.close()
        _assert_row(row)
    finally:
        try:
            cur = conn.cursor()
            cur.execute("drop schema if exists " + _quote_ident(schema) + " cascade")
            cur.close()
        finally:
            conn.close()