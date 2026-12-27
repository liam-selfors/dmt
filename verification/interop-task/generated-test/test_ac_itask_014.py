# hotdocs-criterion: sha256:cf5152f008f55235c30684fc5138211f2595a72a564255bf85b78361daf2bf26
import json
import os
import re
import uuid

import pytest

import interop_task


def _admin_dsn():
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    return dsn


def _drop_database(psycopg, admin_dsn, name):
    conn = psycopg.connect(admin_dsn, autocommit=True)
    try:
        try:
            conn.execute("DROP DATABASE IF EXISTS " + name + " WITH (FORCE)")
        except Exception:
            conn.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()",
                [name],
            )
            conn.execute("DROP DATABASE IF EXISTS " + name)
    finally:
        conn.close()


@pytest.fixture
def pg_database():
    admin_dsn = _admin_dsn()
    psycopg = pytest.importorskip("psycopg")
    from psycopg import conninfo as pg_conninfo

    name = "dmt_itask014_" + uuid.uuid4().hex[:16]
    conn = psycopg.connect(admin_dsn, autocommit=True)
    try:
        try:
            conn.execute("CREATE DATABASE " + name)
        except psycopg.errors.InsufficientPrivilege:
            pytest.skip("the role can't create databases")
    finally:
        conn.close()
    db_dsn = pg_conninfo.make_conninfo(admin_dsn, dbname=name)
    try:
        yield psycopg, db_dsn
    finally:
        _drop_database(psycopg, admin_dsn, name)


def _index_block(text, index_name):
    lines = text.splitlines()
    name_re = re.compile(r"name:\s*[\"']?" + re.escape(index_name) + r"[\"']?\s*(,|\}|$)")
    hit = None
    for i, line in enumerate(lines):
        if name_re.search(line):
            hit = i
            break
    assert hit is not None, "index " + index_name + " not found in model file:\n" + text
    # Walk back to the list item that holds this name.
    start = hit
    dash_col = None
    for j in range(hit, -1, -1):
        m = re.match(r"^(\s*)- ", lines[j])
        if m:
            start = j
            dash_col = len(m.group(1))
            break
    if dash_col is None:
        return lines[hit]
    block = [lines[start]]
    for line in lines[start + 1:]:
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        if indent <= dash_col:
            break
        block.append(line)
    return "\n".join(block)


def _strip_quotes(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return value


def _opclasses(block):
    m = re.search(r"opclass:\s*\[(.*?)\]", block, re.S)
    if m:
        return [_strip_quotes(v) for v in m.group(1).split(",") if v.strip()]
    lines = block.splitlines()
    for i, line in enumerate(lines):
        mm = re.match(r"^(\s*)(- )?opclass:\s*$", line)
        if mm:
            base = len(mm.group(1)) + (2 if mm.group(2) else 0)
            items = []
            for nxt in lines[i + 1:]:
                indent = len(nxt) - len(nxt.lstrip())
                stripped = nxt.strip()
                if stripped.startswith("- ") and indent >= base:
                    items.append(_strip_quotes(stripped[2:]))
                elif stripped.startswith("-") and stripped == "-":
                    items.append("")
                else:
                    break
            return items
    return None


def test_ac_itask_014_note_for_extension_schema(pg_database, tmp_path, monkeypatch, capsys):
    psycopg, db_dsn = pg_database
    s = "s_" + uuid.uuid4().hex[:12]
    x = "x_" + uuid.uuid4().hex[:12]

    conn = psycopg.connect(db_dsn, autocommit=True)
    try:
        conn.execute("CREATE SCHEMA " + x)
        try:
            conn.execute("CREATE EXTENSION pg_trgm SCHEMA " + x)
        except psycopg.errors.InsufficientPrivilege:
            pytest.skip("the role can't create the pg_trgm extension")
        except (psycopg.errors.UndefinedFile, psycopg.errors.FeatureNotSupported):
            pytest.skip("pg_trgm is not available on this server")
        conn.execute("CREATE SCHEMA " + s)
        conn.execute("CREATE TABLE " + s + ".t (id bigint primary key, label text)")
        conn.execute(
            "CREATE INDEX ix_l ON " + s + ".t USING gin (label " + x + ".gin_trgm_ops)"
        )
    finally:
        conn.close()

    project = tmp_path / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\nprofile: shop\n", encoding="utf-8"
    )
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: postgres\n"
        "      dsn: " + json.dumps(db_dsn) + "\n"
        "      schema: " + json.dumps(s) + "\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    capsys.readouterr()
    rc = interop_task.main(
        ["import", "warehouse", "--project-dir", str(project), "--schema", s, "--out", "models"]
    )
    captured = capsys.readouterr()

    assert rc == 0, "stdout:\n" + captured.out + "\nstderr:\n" + captured.err

    models = project / "models"
    candidates = [p for p in models.rglob("*.yml") if p.stem == "t"]
    assert len(candidates) == 1, "expected one t model, found " + repr(
        [str(p) for p in models.rglob("*")]
    )
    text = candidates[0].read_text(encoding="utf-8")

    block = _index_block(text, "ix_l")
    assert re.search(r"method:\s*[\"']?gin[\"']?\s*(,|\}|$)", block, re.M), (
        "index ix_l has no postgres method gin:\n" + block
    )
    opclasses = _opclasses(block)
    assert opclasses is not None, "index ix_l has no opclass:\n" + block
    assert len(opclasses) == 1, "expected one opclass, got " + repr(opclasses)
    assert opclasses[0].endswith("gin_trgm_ops"), "opclass " + repr(opclasses[0])

    assert any(
        line.startswith("note: extension pg_trgm is installed in schema")
        for line in captured.err.splitlines()
    ), "stderr:\n" + captured.err