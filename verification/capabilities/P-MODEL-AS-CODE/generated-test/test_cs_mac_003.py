# hotdocs-criterion: sha256:4c18cf54e21d65a4890d628f7bb58b90937fc1d42ab5ceee1e893894622a04bb
import decimal
import os
import uuid

import pytest

import compile_task  # noqa: F401  (component under test is importable)
import dmt_cli


CONVERGED = "Converged: a fresh plan has no changes."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _model_text(uuid_default_sql):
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
        "          sql: " + repr(uuid_default_sql) + "\n"
    )


def _write_project(project_dir, output_lines, uuid_default_sql):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\n" + "config-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n" + "".join("      " + line + "\n" for line in output_lines)
        )
    with open(os.path.join(project_dir, "models", "item.yml"), "w") as fh:
        fh.write(_model_text(uuid_default_sql))


def _run(argv, capsys):
    capsys.readouterr()
    code = dmt_cli.main(argv)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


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


@pytest.mark.parametrize("adapter", ["duckdb", "postgres"])
def test_cs_mac_003_unquoted_and_raw_defaults_converge(adapter, tmp_path, monkeypatch, capsys):
    project_dir = str(tmp_path / "proj")
    os.makedirs(project_dir)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(project_dir)

    cleanup = None
    if adapter == "duckdb":
        duckdb = pytest.importorskip("duckdb")
        db_path = str(tmp_path / "shop.duckdb")
        schema = "main"
        _write_project(
            project_dir,
            ["type: duckdb", "path: " + repr(db_path), "schema: " + schema],
            "uuid()",
        )
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "dmt_mac003_" + uuid.uuid4().hex[:12]
        _write_project(
            project_dir,
            ["type: postgres", "dsn: " + repr(dsn), "schema: " + schema],
            "gen_random_uuid()",
        )

        def cleanup():
            conn = _connect_postgres(dsn)
            try:
                cur = conn.cursor()
                cur.execute('drop schema if exists "' + schema + '" cascade')
            finally:
                conn.close()

    common = ["--project-dir", project_dir, "--profiles-dir", project_dir]
    try:
        apply_code, apply_out = _run(["apply"] + common, capsys)
        assert apply_code == 0, apply_out
        assert CONVERGED in apply_out, apply_out

        plan_code, plan_out = _run(["plan"] + common + ["--detailed-exitcode"], capsys)
        assert plan_code == 0, plan_out

        if adapter == "duckdb":
            conn = duckdb.connect(db_path)
            try:
                conn.execute("insert into main.item (id) values (1)")
                row = conn.execute(
                    "select qty, rate, active, token from main.item where id = 1"
                ).fetchone()
            finally:
                conn.close()
        else:
            conn = _connect_postgres(dsn)
            try:
                cur = conn.cursor()
                cur.execute('insert into "' + schema + '".item (id) values (1)')
                cur.execute(
                    'select qty, rate, active, token from "' + schema + '".item where id = 1'
                )
                row = cur.fetchone()
            finally:
                conn.close()

        assert row is not None
        qty, rate, active, token = row
        assert qty == 0
        assert decimal.Decimal(str(rate)) == decimal.Decimal("0.10")
        assert active is False or active == 0 and not isinstance(active, bool) is False
        assert active is False
        assert token is not None
    finally:
        if cleanup is not None:
            cleanup()