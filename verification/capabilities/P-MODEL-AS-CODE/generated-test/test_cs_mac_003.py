# hotdocs-criterion: sha256:14e5a225fc83db1c75e0689af6e95c638eb8776c4c45c13e596b93881af85d0c
import os
import uuid
from decimal import Decimal

import pytest

import compile_task
import dependency_graph
import dmt_cli
import dmt_init
import manifest_types
import model_compiler
import model_file_loader
import model_schema
import package_manager
import project_config
import selector_engine
import state_compare
import type_system


CONVERGED = "Converged: a fresh plan has no changes."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def run_dmt(argv, capsys):
    capsys.readouterr()
    try:
        code = dmt_cli.main(list(argv))
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def model_text(adapter):
    token_sql = "gen_random_uuid()" if adapter == "postgres" else "uuid()"
    lines = [
        "version: 1",
        "entities:",
        "  - name: item",
        "    columns:",
        "      - name: id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: qty",
        "        type: integer",
        "        default: 0",
        "      - name: rate",
        "        type: decimal(5,2)",
        "        default: 0.10",
        "      - name: active",
        "        type: boolean",
        "        default: false",
        "      - name: token",
        "        type: uuid",
        "        default: {sql: " + '"' + token_sql + '"' + "}",
    ]
    return "\n".join(lines) + "\n"


def write_project(project_dir, adapter, output_lines):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: mac003\nconfig-version: 1\nprofile: mac003\n")
    with open(os.path.join(project_dir, "models", "item.yml"), "w") as f:
        f.write(model_text(adapter))
    profile = ["mac003:", "  target: dev", "  outputs:", "    dev:"]
    profile += ["      " + line for line in output_lines]
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write("\n".join(profile) + "\n")


def yaml_str(value):
    # JSON-style double-quoted string is valid YAML
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def apply_and_plan(project_dir, capsys):
    common = ["--project-dir", project_dir, "--profiles-dir", project_dir, "--target", "dev"]
    apply_code, apply_out = run_dmt(["apply"] + common, capsys)
    assert apply_code == 0, apply_out
    assert CONVERGED in apply_out, apply_out
    plan_code, plan_out = run_dmt(["plan"] + common + ["--detailed-exitcode"], capsys)
    assert plan_code == 0, plan_out


def check_row(row):
    qty, rate, active, token = row
    assert qty == 0
    assert Decimal(str(rate)) == Decimal("0.10")
    assert active is False or active == 0 and not isinstance(active, bool) and False
    assert token is not None
    uuid.UUID(str(token))


def test_cs_mac_003_duckdb(tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    project_dir = str(tmp_path / "proj")
    db_path = str(tmp_path / "mac003.duckdb")
    write_project(
        project_dir,
        "duckdb",
        ["type: duckdb", "path: " + yaml_str(db_path), "schema: main"],
    )
    monkeypatch.chdir(project_dir)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    apply_and_plan(project_dir, capsys)

    con = duckdb.connect(db_path)
    try:
        con.execute("insert into main.item (id) values (1)")
        row = con.execute(
            "select qty, rate, active, token from main.item where id = 1"
        ).fetchone()
    finally:
        con.close()
    assert row is not None
    qty, rate, active, token = row
    assert qty == 0
    assert Decimal(str(rate)) == Decimal("0.10")
    assert active is False
    assert token is not None
    uuid.UUID(str(token))


def pg_connect(dsn):
    try:
        import psycopg  # noqa: F401
        conn = psycopg.connect(dsn)
        conn.autocommit = True
        return conn
    except ImportError:
        pass
    try:
        import psycopg2
    except ImportError:
        pytest.skip("no PostgreSQL driver installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def test_cs_mac_003_postgres(tmp_path, capsys, monkeypatch):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    conn = pg_connect(dsn)
    schema = "dmt_mac003_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "proj")
    write_project(
        project_dir,
        "postgres",
        ["type: postgres", "dsn: " + yaml_str(dsn), "schema: " + schema],
    )
    monkeypatch.chdir(project_dir)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    try:
        apply_and_plan(project_dir, capsys)

        cur = conn.cursor()
        cur.execute("insert into " + schema + ".item (id) values (1)")
        cur.execute(
            "select qty, rate, active, token from " + schema + ".item where id = 1"
        )
        row = cur.fetchone()
        cur.close()
        assert row is not None
        qty, rate, active, token = row
        assert qty == 0
        assert Decimal(str(rate)) == Decimal("0.10")
        assert active is False
        assert token is not None
        uuid.UUID(str(token))
    finally:
        try:
            cur = conn.cursor()
            cur.execute("drop schema if exists " + schema + " cascade")
            cur.close()
        finally:
            conn.close()