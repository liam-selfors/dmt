# hotdocs-criterion: sha256:0d6f75ea6b8dbb2ea9817463767c2fb1b94e1a81334986239edd4153eb278491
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
        "        references: \"ref('customer')\"\n",
    )


def _run(verb, project_dir, *args):
    argv = [verb] + list(args) + [
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
    ]
    return deploy_task.main(argv)


def test_cs_ri_002_postgres_rejects_orphan_order(tmp_path, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    schema = "dmt_ri002_" + uuid.uuid4().hex[:12]
    project_dir = str(tmp_path / "project")
    os.makedirs(project_dir)
    _build_project(project_dir, dsn, schema)

    try:
        code = _run("apply", project_dir)
        out = capsys.readouterr()
        assert code == 0, "apply failed:\n" + out.out + "\n" + out.err

        with psycopg.connect(dsn, autocommit=True) as conn:
            with pytest.raises(psycopg.Error) as excinfo:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO " + schema + ".orders (id, customer_id) "
                        "VALUES (1, 99)"
                    )
            err = excinfo.value
            sqlstate = getattr(err, "sqlstate", None)
            fk_cls = getattr(getattr(psycopg, "errors", None), "ForeignKeyViolation", None)
            assert sqlstate == "23503" or (
                fk_cls is not None and isinstance(err, fk_cls)
            ), "expected a foreign key violation, got " + repr(err)

            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM " + schema + ".orders")
                assert cur.fetchone()[0] == 0
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                with conn.cursor() as cur:
                    cur.execute("DROP SCHEMA IF EXISTS " + schema + " CASCADE")
        except Exception:
            pass