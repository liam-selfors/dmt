# hotdocs-criterion: sha256:a95ef5ed06d8b7137d3193c800e5ade1696e9ff7c8d7d7b190b7d692b2bcf5fd
"""CS-MAC-003: unquoted scalar defaults and raw-SQL defaults converge on duckdb and postgres.

Given, for each of a duckdb target and a postgres target, a project whose entity
item has the columns id bigint primary key, qty integer default 0, rate
decimal(5,2) default 0.10, active boolean default false, and token uuid with a
raw-SQL default; when "dmt apply" runs, then "dmt plan --detailed-exitcode";
then the apply exits 0 and prints "Converged: a fresh plan has no changes.", the
plan exits 0, and a row inserted with only id gets qty 0, rate 0.10, active
false and a non-null token.
"""

import json
import os
import uuid
from decimal import Decimal
from pathlib import Path

import pytest

import compile_task  # noqa: F401  (component under test is importable)
import dmt_cli


PROJECT_NAME = "cs_mac_003"
CONVERGED = "Converged: a fresh plan has no changes."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _run(argv, capsys):
    """Run dmt in-process, returning (exit code, combined output)."""
    capsys.readouterr()
    try:
        rc = dmt_cli.main(list(argv))
    except SystemExit as exc:  # a verb may exit instead of returning
        code = exc.code
        if code is None:
            rc = 0
        elif isinstance(code, int):
            rc = code
        else:
            rc = 1
    captured = capsys.readouterr()
    return rc, captured.out + captured.err


def _model_text(token_sql):
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: item\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: qty\n"
        "        type: integer\n"
        "        default: 0\n"
        "      - name: rate\n"
        "        type: decimal(5,2)\n"
        "        default: 0.10\n"
        "      - name: active\n"
        "        type: boolean\n"
        "        default: false\n"
        "      - name: token\n"
        "        type: uuid\n"
        "        default:\n"
        "          sql: " + json.dumps(token_sql) + "\n"
    )


def _write_project(project_dir, output_lines, token_sql):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: " + PROJECT_NAME + "\n" + "config-version: 1\n"
    )
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "item.yml").write_text(_model_text(token_sql))
    profiles = (
        PROJECT_NAME + ":\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for line in output_lines:
        profiles += "      " + line + "\n"
    (project_dir / "profiles.yml").write_text(profiles)


def _common_args(project_dir):
    return [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
        "--target",
        "dev",
    ]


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
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _assert_apply_and_plan(project_dir, capsys):
    common = _common_args(project_dir)

    rc, out = _run(["apply"] + common, capsys)
    assert rc == 0, "dmt apply exited " + repr(rc) + ":\n" + out
    assert CONVERGED in out, "apply output lacks the converged line:\n" + out

    rc, out = _run(["plan"] + common + ["--detailed-exitcode"], capsys)
    assert rc == 0, "dmt plan --detailed-exitcode exited " + repr(rc) + ":\n" + out


def _assert_row(row):
    assert row is not None, "the inserted row was not found"
    qty, rate, active, token = row
    assert qty == 0
    assert Decimal(str(rate)) == Decimal("0.10")
    assert active is False or active == 0 and not isinstance(active, bool) and False, (
        "active should be false, got " + repr(active)
    )
    assert active is False
    assert token is not None


def test_cs_mac_003_duckdb(tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project_dir = tmp_path / "proj"
    db_path = (tmp_path / "warehouse.duckdb").resolve()
    _write_project(
        project_dir,
        [
            "type: duckdb",
            "path: " + json.dumps(str(db_path)),
            "schema: main",
        ],
        "uuid()",
    )
    monkeypatch.chdir(project_dir)

    _assert_apply_and_plan(project_dir, capsys)

    conn = duckdb.connect(str(db_path))
    try:
        conn.execute("insert into main.item (id) values (1)")
        row = conn.execute(
            "select qty, rate, active, token from main.item where id = 1"
        ).fetchone()
    finally:
        conn.close()
    _assert_row(row)


def test_cs_mac_003_postgres(tmp_path, capsys, monkeypatch):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    schema = "cs_mac_003_" + uuid.uuid4().hex[:10]
    admin = _pg_connect(dsn)
    try:
        project_dir = tmp_path / "proj"
        _write_project(
            project_dir,
            [
                "type: postgres",
                "dsn: " + json.dumps(dsn),
                "schema: " + schema,
            ],
            "gen_random_uuid()",
        )
        monkeypatch.chdir(project_dir)

        _assert_apply_and_plan(project_dir, capsys)

        cur = admin.cursor()
        table = _quote_ident(schema) + ".item"
        cur.execute("insert into " + table + " (id) values (1)")
        cur.execute("select qty, rate, active, token from " + table + " where id = 1")
        row = cur.fetchone()
        cur.close()
        _assert_row(row)
    finally:
        try:
            cur = admin.cursor()
            cur.execute("drop schema if exists " + _quote_ident(schema) + " cascade")
            cur.close()
        finally:
            admin.close()