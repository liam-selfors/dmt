# hotdocs-criterion: sha256:810fc3c8f9b9abc3aaa3af018b2c867930d49ce53089f338c711a32ec1cf8fd7
import json
import os
import uuid

import pytest

import deploy_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _dsn_or_skip():
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    return dsn


def _psycopg_or_skip():
    return pytest.importorskip("psycopg")


def _fresh(prefix):
    return prefix + uuid.uuid4().hex[:12]


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root, name, extension, profile_output_lines):
    project_dir = os.path.join(root, "project")
    profiles_dir = os.path.join(root, "profiles")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: " + name + "\n"
        + "config-version: 1\n"
        + "profile: " + name + "\n"
        + "postgres: {extensions: [" + extension + "]}\n",
    )
    _write(
        os.path.join(project_dir, "models", "widget.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: widget\n"
        + "    columns:\n"
        + "      - name: id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: label\n"
        + "        type: string(50)\n",
    )
    lines = [
        name + ":",
        "  target: dev",
        "  outputs:",
        "    dev:",
        "      type: postgres",
    ]
    for line in profile_output_lines:
        lines.append("      " + line)
    _write(os.path.join(profiles_dir, "profiles.yml"), "\n".join(lines) + "\n")
    return project_dir, profiles_dir


def _run_apply(project_dir, profiles_dir, capfd):
    argv = [
        "apply",
        "--project-dir", project_dir,
        "--profiles-dir", profiles_dir,
        "--target", "dev",
    ]
    try:
        rc = deploy_task.main(argv)
    except SystemExit as exc:
        rc = exc.code
    captured = capfd.readouterr()
    return rc, captured.out + "\n" + captured.err


def test_unknown_extension_error_has_no_rights_hint(tmp_path, capfd, monkeypatch):
    dsn = _dsn_or_skip()
    psycopg = _psycopg_or_skip()
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    schema = _fresh("dmt_t_")
    name = "ext_missing"
    project_dir, profiles_dir = _build_project(
        str(tmp_path), name, "dmt_no_such_extension",
        ["dsn: " + json.dumps(dsn), "schema: " + schema],
    )
    try:
        rc, output = _run_apply(project_dir, profiles_dir, capfd)
        assert rc == 1, output
        assert "dmt_no_such_extension" in output, output
        for line in output.splitlines():
            assert not line.startswith("could not create extension"), output
            assert not line.strip().startswith("could not create extension"), output
    finally:
        try:
            with psycopg.connect(dsn, autocommit=True) as conn:
                conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
        except Exception:
            pass


def _terminate(conn, dbname):
    try:
        conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = %s AND pid <> pg_backend_pid()",
            [dbname],
        )
    except Exception:
        pass


def test_permission_denied_extension_prints_rights_hint(tmp_path, capfd, monkeypatch):
    dsn = _dsn_or_skip()
    psycopg = _psycopg_or_skip()
    from psycopg import conninfo as pg_conninfo

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)

    dbname = _fresh("dmt_db_")
    role = _fresh("dmt_role_")
    password = "pw_" + uuid.uuid4().hex[:16]

    try:
        admin = psycopg.connect(dsn, autocommit=True)
    except Exception as exc:
        pytest.skip("cannot connect to " + DSN_VAR + ": " + str(exc))

    created_role = False
    created_db = False
    try:
        try:
            rows = admin.execute(
                "SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm'"
            ).fetchall()
        except Exception as exc:
            pytest.skip("cannot list available extensions: " + str(exc))
        if not rows:
            pytest.skip("pg_trgm is not available on the server")

        try:
            admin.execute(
                'CREATE ROLE "' + role + '" LOGIN PASSWORD ' + "'" + password + "'"
            )
            created_role = True
            admin.execute('CREATE DATABASE "' + dbname + '"')
            created_db = True
        except Exception as exc:
            pytest.skip("cannot create a database and a role: " + str(exc))

        db_dsn = pg_conninfo.make_conninfo(dsn, dbname=dbname)
        try:
            with psycopg.connect(db_dsn, autocommit=True) as dbconn:
                present = dbconn.execute(
                    "SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm'"
                ).fetchall()
                if present:
                    pytest.skip("pg_trgm is already installed in the fresh database")
                dbconn.execute(
                    'GRANT CREATE, USAGE ON SCHEMA public TO "' + role + '"'
                )
        except pytest.skip.Exception:
            raise
        except Exception as exc:
            pytest.skip("cannot set up the fresh database: " + str(exc))

        role_dsn = pg_conninfo.make_conninfo(
            dsn, dbname=dbname, user=role, password=password
        )
        try:
            with psycopg.connect(role_dsn, autocommit=True):
                pass
        except Exception as exc:
            pytest.skip("cannot connect as the fresh role: " + str(exc))

        name = "ext_rights"
        project_dir, profiles_dir = _build_project(
            str(tmp_path), name, "pg_trgm",
            ["dsn: " + json.dumps(role_dsn), "schema: public"],
        )
        rc, output = _run_apply(project_dir, profiles_dir, capfd)
        assert rc == 1, output
        assert (
            "could not create extension pg_trgm: the role needs the right to create it"
            in output
        ), output
    finally:
        if created_db:
            _terminate(admin, dbname)
            try:
                admin.execute('DROP DATABASE IF EXISTS "' + dbname + '" WITH (FORCE)')
            except Exception:
                _terminate(admin, dbname)
                try:
                    admin.execute('DROP DATABASE IF EXISTS "' + dbname + '"')
                except Exception:
                    pass
        if created_role:
            try:
                admin.execute('DROP ROLE IF EXISTS "' + role + '"')
            except Exception:
                pass
        try:
            admin.close()
        except Exception:
            pass