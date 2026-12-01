# hotdocs-criterion: sha256:6742e02dd3eab5a51adffad4e3398ac894695c4425f0c107ee31aec01be6e307
import os

import pytest

import conformance_task


DSN_ENV = "DMT_TEST_POSTGRES_DSN"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _dsn():
    dsn = os.environ.get(DSN_ENV)
    if not dsn:
        pytest.skip(DSN_ENV + " is not set")
    return dsn


def _schemas(psycopg, dsn):
    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT schema_name FROM information_schema.schemata")
            return {row[0] for row in cur.fetchall()}


def _write_project(project_dir, dsn):
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + repr(dsn) + "\n"
        "      schema: public\n"
        "      threads: 1\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")


def test_ac_conf_005_postgres_orphan_rejected_and_scratch_schema_dropped(
    tmp_path, capsys, monkeypatch
):
    dsn = _dsn()
    psycopg = pytest.importorskip("psycopg")

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write_project(project_dir, dsn)

    before = _schemas(psycopg, dsn)

    rc = conformance_task.main(
        [
            "conformance",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
            "--target",
            "dev",
        ]
    )

    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert rc == 0, output

    # No check failed or was skipped; in particular the orphan check passed,
    # which on postgres (native foreign keys) means the orphan insert was rejected.
    assert "FAIL " not in output, output
    assert "SKIP " not in output, output
    assert "FAIL orphan" not in output, output
    assert "orphan row accepted" not in output, output

    after = _schemas(psycopg, dsn)
    leftover = after - before
    assert leftover == set(), "scratch schema(s) remain: " + repr(sorted(leftover))