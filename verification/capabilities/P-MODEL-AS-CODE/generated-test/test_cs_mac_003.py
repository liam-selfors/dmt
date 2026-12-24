# hotdocs-criterion: sha256:37210ccf4fcdb9d4d0df38d9dc14cb439326a5d2f40e974f119642037238b2d3
"""CS-MAC-003: unquoted numeric/boolean defaults and raw-SQL defaults converge.

For each of a duckdb target and a postgres target, a project whose entity
``item`` declares unquoted defaults (0, 0.10, false) and a raw SQL uuid
default is applied; the apply must report convergence, a following
``dmt plan --detailed-exitcode`` must exit 0, and a row inserted with only
``id`` must receive every declared default (liam-selfors/dmt#82).
"""

import os
import uuid
from decimal import Decimal

import pytest

import compile_task  # noqa: F401  (component under test, imported per rules)
import dmt_cli


CONVERGED = "Converged: a fresh plan has no changes."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
        "          sql: " + '"' + token_sql + '"' + "\n"
    )


def _yaml_str(value):
    # A double-quoted YAML scalar; escape backslashes and quotes.
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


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
    except ImportError:
        pytest.skip("no postgres driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def _run(argv, capsys):
    capsys.readouterr()
    code = dmt_cli.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_mac_003_unquoted_defaults_converge(adapter, tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = tmp_path / "proj"
    (project_dir / "models").mkdir(parents=True)

    pg_conn = None
    schema_name = None

    if adapter == "duckdb":
        duckdb = pytest.importorskip("duckdb")
        db_path = str(tmp_path / "item.duckdb")
        output = (
            "      type: duckdb\n"
            "      path: " + _yaml_str(db_path) + "\n"
            "      schema: main\n"
        )
        token_sql = "uuid()"
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema_name = "dmt_cs_mac_003_" + uuid.uuid4().hex[:12]
        pg_conn = _pg_connect(dsn)
        output = (
            "      type: postgres\n"
            "      dsn: " + _yaml_str(dsn) + "\n"
            "      schema: " + schema_name + "\n"
        )
        token_sql = "gen_random_uuid()"

    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n"
    )
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + output
    )
    (project_dir / "models" / "item.yml").write_text(_model_text(token_sql))

    monkeypatch.chdir(project_dir)
    common = ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]

    try:
        apply_code, apply_out, apply_err = _run(["apply"] + common, capsys)
        assert apply_code == 0, (
            "apply exited " + repr(apply_code) + "\nstdout:\n" + apply_out
            + "\nstderr:\n" + apply_err
        )
        assert CONVERGED in apply_out + apply_err, (
            "apply did not report convergence\nstdout:\n" + apply_out
            + "\nstderr:\n" + apply_err
        )

        plan_code, plan_out, plan_err = _run(
            ["plan"] + common + ["--detailed-exitcode"], capsys
        )
        assert plan_code == 0, (
            "plan --detailed-exitcode exited " + repr(plan_code) + "\nstdout:\n"
            + plan_out + "\nstderr:\n" + plan_err
        )

        if adapter == "duckdb":
            con = duckdb.connect(db_path)
            try:
                con.execute("insert into main.item (id) values (1)")
                row = con.execute(
                    "select qty, rate, active, token from main.item where id = 1"
                ).fetchone()
            finally:
                con.close()
        else:
            cur = pg_conn.cursor()
            try:
                cur.execute("insert into " + schema_name + ".item (id) values (1)")
                cur.execute(
                    "select qty, rate, active, token from "
                    + schema_name + ".item where id = 1"
                )
                row = cur.fetchone()
            finally:
                cur.close()

        assert row is not None
        qty, rate, active, token = row
        assert qty == 0
        assert Decimal(str(rate)) == Decimal("0.10")
        assert active is False or active == False  # noqa: E712
        assert active is not None
        assert token is not None
    finally:
        if pg_conn is not None:
            try:
                cur = pg_conn.cursor()
                cur.execute("drop schema if exists " + schema_name + " cascade")
                cur.close()
            except Exception:
                pass
            pg_conn.close()