# hotdocs-criterion: sha256:f46872af4ec92882dff920c3c3f9b4984119c7924e1ff284eea6c27cfeafd0f0
import json
import os
import re
import uuid
from pathlib import Path

import pytest

import interop_task


DSN_VAR = "DMT_TEST_POSTGRES_DSN"


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _strip_scalar(text):
    text = text.strip()
    if " #" in text:
        text = text.split(" #", 1)[0].strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1]
    return text


def _index_block(lines, name):
    """Return the lines of the YAML list item (an index mapping) named `name`."""
    pat = re.compile(r"^(\s*)(-\s+)?name:\s*['\"]?" + re.escape(name) + r"['\"]?\s*(#.*)?$")
    for i, line in enumerate(lines):
        m = pat.match(line)
        if not m:
            continue
        if m.group(2):
            start = i
            key_col = len(m.group(1)) + len(m.group(2))
        else:
            key_col = len(m.group(1))
            start = None
            j = i - 1
            while j >= 0:
                lj = lines[j]
                if lj.strip() == "":
                    j -= 1
                    continue
                dm = re.match(r"^(\s*)-\s+", lj)
                if dm and len(dm.group(0)) == key_col:
                    start = j
                    break
                if _indent(lj) < key_col:
                    break
                j -= 1
            if start is None:
                continue
        block = [lines[start]]
        k = start + 1
        while k < len(lines):
            lk = lines[k]
            if lk.strip() == "" or _indent(lk) >= key_col:
                block.append(lk)
                k += 1
                continue
            break
        return block, key_col
    return None, None


def _key_value(block, key_col, key):
    """Find `key:` at the item's key column; return (inline_value, following_lines)."""
    for i, line in enumerate(block):
        body = line
        if i == 0:
            body = re.sub(r"^\s*-\s+", lambda m: " " * len(m.group(0)), line)
        m = re.match(r"^(\s*)" + re.escape(key) + r":(.*)$", body)
        if m and len(m.group(1)) >= key_col:
            col = len(m.group(1))
            rest = []
            for nxt in block[i + 1:]:
                if nxt.strip() == "" or _indent(nxt) > col or (
                    _indent(nxt) == col and nxt.lstrip().startswith("- ")
                ):
                    rest.append(nxt)
                    continue
                break
            return m.group(2), rest, col
    return None, None, None


def _postgres_mapping(block, key_col):
    inline, rest, col = _key_value(block, key_col, "postgres")
    assert inline is not None, "index has no postgres key:\n" + "\n".join(block)
    inline = inline.strip()
    method = None
    opclass = None
    if inline.startswith("{"):
        # flow mapping, e.g. {method: gin, opclass: [x.gin_trgm_ops]}
        mm = re.search(r"method:\s*([^,}\s]+)", inline)
        if mm:
            method = _strip_scalar(mm.group(1))
        om = re.search(r"opclass:\s*\[([^\]]*)\]", inline)
        if om:
            opclass = [_strip_scalar(p) for p in om.group(1).split(",") if p.strip() != ""]
        return method, opclass
    sub_lines = [l for l in rest if l.strip() != ""]
    assert sub_lines, "empty postgres mapping"
    sub_col = _indent(sub_lines[0])
    i = 0
    while i < len(sub_lines):
        line = sub_lines[i]
        if _indent(line) == sub_col:
            m = re.match(r"^\s*(\w+):(.*)$", line)
            if m and m.group(1) == "method":
                method = _strip_scalar(m.group(2))
            elif m and m.group(1) == "opclass":
                val = m.group(2).strip()
                if val.startswith("["):
                    inner = val.strip()[1:]
                    inner = inner.rsplit("]", 1)[0]
                    opclass = [_strip_scalar(p) for p in inner.split(",") if p.strip() != ""]
                else:
                    opclass = []
                    j = i + 1
                    while j < len(sub_lines) and (
                        _indent(sub_lines[j]) > sub_col
                        or (_indent(sub_lines[j]) == sub_col and sub_lines[j].lstrip().startswith("- "))
                    ):
                        item = sub_lines[j].strip()
                        if item.startswith("- "):
                            opclass.append(_strip_scalar(item[2:]))
                        elif item == "-":
                            opclass.append("null")
                        j += 1
                    i = j
                    continue
        i += 1
    return method, opclass


def test_import_warehouse_notes_installed_extension(tmp_path, monkeypatch, capsys):
    dsn = os.environ.get(DSN_VAR)
    if not dsn:
        pytest.skip(DSN_VAR + " is not set")
    psycopg = pytest.importorskip("psycopg")

    s = "dmt_it_" + uuid.uuid4().hex[:12]
    x = "dmt_ext_" + uuid.uuid4().hex[:12]
    created_ext = False

    conn = psycopg.connect(dsn, autocommit=True)
    try:
        cur = conn.cursor()
        cur.execute(
            "select n.nspname from pg_extension e join pg_namespace n "
            "on n.oid = e.extnamespace where e.extname = 'pg_trgm'"
        )
        row = cur.fetchone()
        if row is None:
            cur.execute('create schema "' + x + '"')
            cur.execute('create extension pg_trgm schema "' + x + '"')
            created_ext = True
            ext_schema = x
        else:
            ext_schema = row[0]

        cur.execute('create schema "' + s + '"')
        cur.execute('create table "' + s + '".t (id bigint primary key, label text)')
        cur.execute(
            'create index ix_l on "' + s + '".t using gin (label "'
            + ext_schema + '".gin_trgm_ops)'
        )

        project = tmp_path / "proj"
        project.mkdir()
        (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
        (project / "profiles.yml").write_text(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: postgres\n"
            "      dsn: " + json.dumps(dsn) + "\n"
            "      schema: " + json.dumps(s) + "\n"
            "      threads: 1\n"
        )
        monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
        monkeypatch.delenv("DMT_TARGET", raising=False)

        capsys.readouterr()
        rc = interop_task.main(
            ["import", "warehouse", "--project-dir", str(project),
             "--schema", s, "--out", "models"]
        )
        captured = capsys.readouterr()
        assert rc == 0, captured.err

        models = project / "models"
        candidates = sorted(p for p in models.rglob("*.yml") if p.name.lower() == "t.yml")
        assert candidates, "no t model written; files: " + repr(
            sorted(str(p) for p in models.rglob("*"))
        )
        text = candidates[0].read_text()
        lines = text.splitlines()

        block, key_col = _index_block(lines, "ix_l")
        assert block is not None, "index ix_l not found in:\n" + text
        method, opclass = _postgres_mapping(block, key_col)
        assert method == "gin", text
        assert opclass is not None, text
        assert len(opclass) == 1, opclass
        assert opclass[0].endswith("gin_trgm_ops"), opclass

        err_lines = captured.err.splitlines()
        assert any(
            l.startswith("note: extension pg_trgm is installed in schema") for l in err_lines
        ), captured.err
    finally:
        try:
            cur = conn.cursor()
            cur.execute('drop schema if exists "' + s + '" cascade')
            if created_ext:
                cur.execute("drop extension if exists pg_trgm")
                cur.execute('drop schema if exists "' + x + '" cascade')
        finally:
            conn.close()