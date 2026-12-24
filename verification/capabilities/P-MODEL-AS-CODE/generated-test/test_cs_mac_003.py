# hotdocs-criterion: sha256:fa74dad05818754e1ef1f0c457cf20613e1537ae9aa9eaae178ad528ef3a6431
"""CS-MAC-003: unquoted numeric/boolean defaults and raw-SQL uuid defaults
converge on duckdb and postgres, and a row inserted with only id gets them."""

import os
import uuid
from decimal import Decimal

import pytest

import compile_task  # noqa: F401  (component under test is importable)
import dmt_cli


CONVERGED = "Converged: a fresh plan has no changes."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def run_dmt(argv, capsys):
    capsys.readouterr()
    try:
        code = dmt_cli.main(list(argv))
    except SystemExit as exc:  # pragma: no cover - defensive
        code = exc.code if isinstance(exc.code, int) else (0 if exc.code is None else 1)
    out = capsys.readouterr()
    return code, out.out, out.err


def model_text(token_sql):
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
        "        default: {sql: " + '"' + token_sql + '"' + "}\n"
    )


def write_project(project_dir, output_lines, token_sql):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" "config-version: 1\n"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for key, value in output_lines:
        profiles += "      " + key + ": " + value + "\n"
    (project_dir / "profiles.yml").write_text(profiles)
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "item.yml").write_text(model_text(token_sql))


def yaml_quote(text):
    # A double-quoted YAML scalar; repr-style escaping of backslash and quote.
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def common_args(project_dir):
    return [
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
        "--target", "dev",
    ]


def apply_and_plan(project_dir, capsys):
    code, out, err = run_dmt(["apply"] + common_args(project_dir), capsys)
    assert code == 0, "apply exit " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + err
    assert CONVERGED in (out + err), "stdout:\n" + out + "\nstderr:\n" + err

    code, out, err = run_dmt(
        ["plan"] + common_args(project_dir) + ["--detailed-exitcode"], capsys
    )
    assert code == 0, "plan exit " + repr(code) + "\nstdout:\n" + out + "\nstderr:\n" + err


def check_row(row):
    qty, rate, active, token = row
    assert qty == 0
    assert Decimal(str(rate)) == Decimal("0.10")
    assert active is False or active == 0 and not isinstance(active, int) or active is False
    assert active is False
    assert token is not None


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)


def test_cs_mac_003_duckdb(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    project_dir = tmp_path / "proj"
    db_path = tmp_path / "warehouse.duckdb"
    write_project(
        project_dir,
        [
            ("type", "duckdb"),
            ("path", yaml_quote(str(db_path))),
            ("schema", "main"),
        ],
        "uuid()",
    )

    apply_and_plan(project_dir, capsys)

    con = duckdb.connect(str(db_path))
    try:
        con.execute("INSERT INTO main.item (id) VALUES (1)")
        row = con.execute(
            "SELECT qty, rate, active, token FROM main.item WHERE id = 1"
        ).fetchone()
    finally:
        con.close()
    assert row is not None
    check_row(row)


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
        pytest.skip("no PostgreSQL driver (psycopg or psycopg2) installed")
    conn = psycopg2.connect(dsn)
    conn.autocommit = True
    return conn


def test_cs_mac_003_postgres(tmp_path, capsys):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    schema = "dmt_cs_mac_003_" + uuid.uuid4().hex[:12]
    project_dir = tmp_path / "proj"
    write_project(
        project_dir,
        [
            ("type", "postgres"),
            ("dsn", yaml_quote(dsn)),
            ("schema", schema),
        ],
        "gen_random_uuid()",
    )

    try:
        apply_and_plan(project_dir, capsys)

        conn = _pg_connect(dsn)
        try:
            cur = conn.cursor()
            cur.execute("INSERT INTO " + schema + ".item (id) VALUES (1)")
            cur.execute(
                "SELECT qty, rate, active, token FROM " + schema + ".item WHERE id = 1"
            )
            row = cur.fetchone()
            cur.close()
        finally:
            conn.close()
        assert row is not None
        check_row(tuple(row))
    finally:
        try:
            conn = _pg_connect(dsn)
            try:
                cur = conn.cursor()
                cur.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
                cur.close()
            finally:
                conn.close()
        except Exception:
            pass