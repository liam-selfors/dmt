# hotdocs-criterion: sha256:e05d76cac63007611ea36699af38b3f2a63bea126ba1c102ecde46196e7b4ab2
import os
import uuid

import pytest

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _project_yml(audit_schema=None):
    text = "name: shop\n" + "config-version: 1\n" + "profile: shop\n"
    if audit_schema is not None:
        text += "defaults:\n" + "  audit_schema: " + repr(audit_schema) + "\n"
    return text


def _entity_yml(name, schema=None):
    text = "version: 1\n" + "entities:\n" + "  - name: " + repr(name) + "\n"
    if schema is not None:
        text += "    schema: " + repr(schema) + "\n"
    text += (
        "    columns:\n"
        + "      - name: "
        + repr("id")
        + "\n"
        + "        type: "
        + repr("bigint")
        + "\n"
        + "        primary_key: true\n"
    )
    return text


def _run(capsys, argv):
    capsys.readouterr()
    rc = deploy_task.main(argv)
    out = capsys.readouterr().out
    return rc, out


def _lines(out):
    return [line.strip() for line in out.splitlines()]


def test_ac_dtask_035(tmp_path, monkeypatch, capsys):
    admin_dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not admin_dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    from psycopg import conninfo as pg_conninfo

    suffix = uuid.uuid4().hex[:10]
    dbname = "dmt-t-" + suffix
    role = "Dmt_T_" + suffix
    password = "pw" + uuid.uuid4().hex
    locked = "locked_" + suffix
    fresh = "fresh_" + suffix
    audit = "audit_" + suffix
    q_db = '"' + dbname + '"'
    q_role = '"' + role + '"'

    try:
        admin = psycopg.connect(admin_dsn, autocommit=True)
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip("cannot connect with DMT_TEST_POSTGRES_DSN: " + str(exc))

    created_db = False
    created_role = False
    try:
        try:
            admin.execute("CREATE ROLE " + q_role + " LOGIN PASSWORD '" + password + "'")
            created_role = True
            admin.execute("CREATE DATABASE " + q_db)
            created_db = True
            db_dsn = pg_conninfo.make_conninfo(admin_dsn, dbname=dbname)
            with psycopg.connect(db_dsn, autocommit=True) as dbconn:
                dbconn.execute("GRANT CREATE, USAGE ON SCHEMA public TO " + q_role)
                dbconn.execute("CREATE SCHEMA " + locked)
                dbconn.execute("GRANT USAGE ON SCHEMA " + locked + " TO " + q_role)
        except Exception as exc:
            pytest.skip("cannot create the test database and role: " + str(exc))

        params = pg_conninfo.conninfo_to_dict(admin_dsn)
        creds = {}
        if params.get("host"):
            creds["host"] = params["host"]
        if params.get("port"):
            creds["port"] = int(str(params["port"]).split(",")[0])
        if params.get("sslmode"):
            creds["sslmode"] = params["sslmode"]

        role_kwargs = dict(creds)
        role_kwargs.update({"user": role, "password": password, "dbname": dbname})
        try:
            with psycopg.connect(**role_kwargs):
                pass
        except Exception as exc:
            pytest.skip("the test role cannot log in: " + str(exc))

        project = tmp_path / "shop"
        project.mkdir()
        profile = "shop:\n" + "  target: " + repr("dev") + "\n" + "  outputs:\n" + "    dev:\n"
        profile += "      type: " + repr("postgres") + "\n"
        for key in ("host", "port", "sslmode"):
            if key in creds:
                profile += "      " + key + ": " + repr(creds[key]) + "\n"
        profile += "      user: " + repr(role) + "\n"
        profile += "      password: " + repr(password) + "\n"
        profile += "      dbname: " + repr(dbname) + "\n"
        profile += "      schema: " + repr("public") + "\n"
        _write(str(project / "profiles.yml"), profile)
        _write(str(project / "dmt_project.yml"), _project_yml())
        _write(str(project / "models" / "customer.yml"), _entity_yml("customer"))

        monkeypatch.delenv("DMT_TARGET", raising=False)
        monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
        monkeypatch.chdir(str(project))
        common = ["--project-dir", str(project), "--profiles-dir", str(project)]

        # plan, then apply, with customer only
        rc, out = _run(capsys, ["plan"] + common)
        assert rc in (0, 2), out
        assert "create schema" not in out.lower(), out

        rc, out = _run(capsys, ["apply"] + common)
        assert rc == 0, out

        with psycopg.connect(db_dsn, autocommit=True) as dbconn:
            row = dbconn.execute("SELECT to_regclass('public.customer')").fetchone()
        assert row is not None and row[0] is not None

        rc, out = _run(capsys, ["plan"] + common + ["--detailed-exitcode"])
        assert rc == 0, out

        # an entity in a schema that does not exist
        extra = str(project / "models" / "extra.yml")
        _write(extra, _entity_yml("orders", fresh))
        rc, out = _run(capsys, ["apply"] + common)
        assert rc == 1, out
        expected = (
            "the role needs the CREATE right on database "
            + q_db
            + " to create a schema: an administrator can run GRANT CREATE ON DATABASE "
            + q_db
            + " TO "
            + q_role
            + ", or create the schema first, after which dmt leaves it alone"
        )
        assert expected in _lines(out), out

        # an entity in a schema where the role has only USAGE
        _write(extra, _entity_yml("orders", locked))
        rc, out = _run(capsys, ["apply"] + common)
        assert rc == 1, out
        assert "GRANT CREATE, USAGE ON SCHEMA " + locked + " TO " + q_role in out, out

        # customer only again, with an audit schema that does not exist
        os.remove(extra)
        _write(str(project / "dmt_project.yml"), _project_yml(audit))
        rc, out = _run(capsys, ["apply"] + common)
        assert rc == 1, out
        assert "GRANT CREATE ON DATABASE " + q_db in out, out
    finally:
        try:
            if created_db:
                try:
                    admin.execute(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = %s AND pid <> pg_backend_pid()",
                        [dbname],
                    )
                except Exception:
                    pass
                try:
                    admin.execute("DROP DATABASE IF EXISTS " + q_db)
                except Exception:
                    try:
                        admin.execute("DROP DATABASE IF EXISTS " + q_db + " WITH (FORCE)")
                    except Exception:
                        pass
            if created_role:
                try:
                    admin.execute("DROP ROLE IF EXISTS " + q_role)
                except Exception:
                    pass
        finally:
            admin.close()