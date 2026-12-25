# hotdocs-criterion: sha256:fb105909e6de69401883ac9e66b228a7756a2b148ddac3685f93bce60ac5393f
"""CS-RI-002: on postgres, a foreign key is enforced natively, so inserting an
orders row whose customer_id has no customer row is rejected by postgres with
a foreign key violation."""

import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(project_dir, dsn, schema):
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(dsn) + "\n"
        "      schema: " + json.dumps(schema) + "\n",
    )
    _write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "  - name: orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        references: \"ref('customer')\"\n"
        "      - name: amount\n"
        "        type: \"decimal(12,2)\"\n",
    )


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def _sqlstate(exc):
    state = getattr(exc, "sqlstate", None)
    if state:
        return state
    diag = getattr(exc, "diag", None)
    if diag is not None:
        return getattr(diag, "sqlstate", None)
    return None


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_cs_ri_002_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _build_project(project_dir, dsn, schema)

    try:
        rc = _run("apply", project_dir)
        out = capsys.readouterr()
        assert rc == 0, "dmt apply failed:\n" + out.out + "\n" + out.err

        with psycopg.connect(dsn, autocommit=True) as conn:
            rejected = None
            try:
                conn.execute(
                    'INSERT INTO "' + schema + '".orders (id, customer_id, amount) '
                    "VALUES (1, 999999, 5)"
                )
            except psycopg.Error as exc:  # noqa: PERF203
                rejected = exc

            assert rejected is not None, (
                "postgres accepted an orders row with an unknown customer_id"
            )
            fk_cls = getattr(getattr(psycopg, "errors", None), "ForeignKeyViolation", None)
            assert _sqlstate(rejected) == "23503" or (
                fk_cls is not None and isinstance(rejected, fk_cls)
            ), "expected a foreign key violation, got: " + repr(rejected)

            rows = conn.execute(
                'SELECT COUNT(*) FROM "' + schema + '".orders'
            ).fetchone()
            assert rows[0] == 0
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass