# hotdocs-criterion: sha256:220bc9bd96edf1ca9e5fa4215b9def6df93451c429ec887a81bcfbac83367fd0
import os
import uuid

import pytest

import deploy_task


MODEL_24 = (
    "version: 1\n"
    "entities:\n"
    "  - name: time_entry\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: hours\n"
    "        type: integer\n"
    "    checks:\n"
    "      - expression: " + '"hours > 0 and hours <= 24"' + "\n"
)

MODEL_20 = MODEL_24.replace("hours <= 24", "hours <= 20")


def _write_project(project_dir, output_lines):
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
    )
    for line in output_lines:
        profiles += "      " + line + "\n"
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    (project_dir / "models" / "time_entry.yml").write_text(MODEL_24, encoding="utf-8")


def _drop_pg_schema(dsn, schema):
    try:
        import psycopg
    except Exception:
        return
    try:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('DROP SCHEMA IF EXISTS "' + schema + '" CASCADE')
    except Exception:
        pass


@pytest.fixture(params=["duckdb", "postgres"])
def project(request, tmp_path, monkeypatch):
    adapter = request.param
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    if adapter == "duckdb":
        db_path = str((project_dir / "dev.duckdb").resolve())
        _write_project(
            project_dir,
            ["type: duckdb", "path: " + repr(db_path), "schema: main"],
        )
        monkeypatch.chdir(project_dir)
        yield project_dir
    else:
        dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
        if not dsn:
            pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
        schema = "dmt_cs_safe_003_" + uuid.uuid4().hex[:12]
        _write_project(
            project_dir,
            ["type: postgres", "dsn: " + repr(dsn), "schema: " + schema],
        )
        monkeypatch.chdir(project_dir)
        try:
            yield project_dir
        finally:
            _drop_pg_schema(dsn, schema)


def _run(capfd, project_dir, *args):
    capfd.readouterr()
    argv = list(args) + [
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
    ]
    code = deploy_task.main(argv)
    out, err = capfd.readouterr()
    return code, out + "\n" + err


def test_cs_safe_003_changed_check_shows_new_and_old(project, capfd):
    code, out = _run(capfd, project, "apply")
    assert code == 0, out
    assert "Converged" in out, out

    code, out = _run(capfd, project, "plan", "--detailed-exitcode")
    assert code == 0, out

    (project / "models" / "time_entry.yml").write_text(MODEL_20, encoding="utf-8")

    code, out = _run(capfd, project, "plan", "--detailed-exitcode")
    assert code == 2, out

    labelled = [
        line.strip() for line in out.splitlines() if line.strip().startswith("-- [")
    ]
    assert labelled, out
    assert any("20" in line for line in labelled), out
    assert any("24" in line for line in labelled), out

    seen = set()
    for line in labelled:
        assert line not in seen, "duplicate line: " + repr(line) + "\n" + out
        seen.add(line)