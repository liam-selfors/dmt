# hotdocs-criterion: sha256:7c8d3252b55c786b1d73b8e2b1347ed39d10f508ec5e65f744118523e50fa39d
"""CS-MAC-003: unquoted scalar defaults and raw-SQL defaults converge on
duckdb and postgres, and a row inserted with only id gets every default."""

import io
import os
import uuid
from decimal import Decimal

import pytest

import dmt_cli


EXPECTED_CONVERGED = "Converged: a fresh plan has no changes."


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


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
        "          sql: " + repr(token_sql) + "\n"
    )


def _write_project(project_dir, profile_output_lines, token_sql):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + "".join("      " + line + "\n" for line in profile_output_lines),
    )
    _write(os.path.join(project_dir, "models", "item.yml"), _model_text(token_sql))


def _run(capsys, monkeypatch, argv):
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    capsys.readouterr()
    code = dmt_cli.main(argv)
    out = capsys.readouterr()
    return code, out.out, out.err


def _connect_postgres(dsn):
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
        pytest.skip("no postgres driver (psycopg or psycopg2) installed")


@pytest.fixture
def clean_env(monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    return monkeypatch


def _apply_then_plan(capsys, monkeypatch, project_dir):
    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]
    code, out, err = _run(capsys, monkeypatch, ["apply"] + common)
    assert code == 0, "apply exit " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert EXPECTED_CONVERGED in out, "stdout:\n" + out + "\nstderr:\n" + err

    code, out, err = _run(
        capsys, monkeypatch, ["plan"] + common + ["--detailed-exitcode"]
    )
    assert code == 0, "plan exit " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + err


def _assert_row(row):
    assert row is not None
    qty, rate, active, token = row
    assert qty == 0
    assert Decimal(str(rate)) == Decimal("0.10")
    assert active is False or active == 0 and not isinstance(active, bool) and False
    assert active is False
    assert token is not None


def test_cs_mac_003_duckdb(tmp_path, capsys, clean_env):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "proj")
    db_path = str(tmp_path / "shop.duckdb")
    _write_project(
        project_dir,
        ["type: duckdb", "path: " + repr(db_path), "schema: main"],
        "uuid()",
    )

    _apply_then_plan(capsys, clean_env, project_dir)

    con = duckdb.connect(db_path)
    try:
        con.execute("INSERT INTO main.item (id) VALUES (1)")
        row = con.execute(
            "SELECT qty, rate, active, token FROM main.item WHERE id = 1"
        ).fetchone()
    finally:
        con.close()
    _assert_row(row)


def test_cs_mac_003_postgres(tmp_path, capsys, clean_env):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    schema = "dmt_cs_mac_003_" + uuid.uuid4().hex[:12]

    conn = _connect_postgres(dsn)
    try:
        cur = conn.cursor()
        cur.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        cur.close()

        project_dir = str(tmp_path / "proj")
        _write_project(
            project_dir,
            ["type: postgres", "dsn: " + repr(dsn), "schema: " + repr(schema)],
            "gen_random_uuid()",
        )

        _apply_then_plan(capsys, clean_env, project_dir)

        cur = conn.cursor()
        cur.execute("INSERT INTO " + schema + ".item (id) VALUES (1)")
        cur.execute(
            "SELECT qty, rate, active, token FROM " + schema + ".item WHERE id = 1"
        )
        row = cur.fetchone()
        cur.close()
        _assert_row(row)
    finally:
        try:
            cur = conn.cursor()
            cur.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
            cur.close()
        finally:
            conn.close()