# hotdocs-criterion: sha256:9113765d61cc8a6bae406b30ddcbd07f6eb3e00aab44dd1bc1cbcf1eff23f21e
"""CS-REV-005: a warehouse that dmt deployed imports back to exactly its model.

Covers: P-REVERSE-ENGINEER

For a duckdb target and a postgres target, a first project declares
subject, owner and stake and applies them with "dmt apply". The schema then
also holds dmt's own dmt_audit and dmt_deploy_lock tables. A second project
with the same profile runs "dmt import warehouse --schema <schema> --out
models" and then "dmt plan --detailed-exitcode".

The test asserts that:
- the import exits 0 and writes exactly subject.yml, owner.yml and stake.yml;
- stake.yml names its index ix_q;
- stake.yml gives k the accepted_values a and b, in that order;
- stake.yml has only the check q >= 0;
- the plan exits 0, which means it has no changes.
"""

import importlib.util
import json
import os
import re
import sys
import uuid
from pathlib import Path

import pytest

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(
        p for p in Path(interop_task.__file__).resolve().parents if p.name == "gen"
    )


_CLI = {}


def _dmt_cli():
    if "m" not in _CLI:
        base = _gen_dir() / "dmt-cli"
        flat = base / "dmt_cli.py"
        path = flat if flat.is_file() else base / "dmt_cli" / "__init__.py"
        assert path.is_file(), "dmt-cli not found at " + str(base)
        _CLI["m"] = load_module(str(path), "dmt_cli")
    return _CLI["m"]


def _common(project):
    return ["--project-dir", str(project), "--profiles-dir", str(project)]


def _run(main, argv, project, capsys, monkeypatch):
    monkeypatch.chdir(str(project))
    capsys.readouterr()
    code = main(list(argv) + _common(project))
    out = capsys.readouterr()
    return code, out.out, out.err


MODEL = "\n".join([
    "version: 1",
    "entities:",
    "  - name: subject",
    "    columns:",
    "      - name: id",
    "        type: bigint",
    "        primary_key: true",
    "  - name: owner",
    "    columns:",
    "      - name: id",
    "        type: bigint",
    "        primary_key: true",
    "  - name: stake",
    "    checks:",
    "      - expression: \"q >= 0\"",
    "    unique_keys:",
    "      - columns: [sid, oid]",
    "    indexes:",
    "      - name: ix_q",
    "        columns: [q]",
    "    columns:",
    "      - name: id",
    "        type: bigint",
    "        identity: true",
    "        primary_key: true",
    "      - name: sid",
    "        type: bigint",
    "        references: \"ref('subject')\"",
    "      - name: oid",
    "        type: bigint",
    "        references: \"ref('owner')\"",
    "      - name: q",
    "        type: integer",
    "      - name: k",
    "        type: string(5)",
    "        accepted_values: [a, b]",
    "",
])


def _write_project(project, output_yaml, with_model):
    project.mkdir(parents=True, exist_ok=True)
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev: " + output_yaml + "\n"
    )
    if with_model:
        (project / "models").mkdir(exist_ok=True)
        (project / "models" / "shop.yml").write_text(MODEL)


def _unquote(s):
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] == '"':
        return json.loads(s)
    if len(s) >= 2 and s[0] == s[-1] == "'":
        return s[1:-1].replace("''", "'")
    return s


def _accepted_values_lists(text):
    lines = text.splitlines()
    found = []
    for i, line in enumerate(lines):
        m = re.search(r"accepted_values:\s*(.*)$", line)
        if not m:
            continue
        rest = m.group(1).strip()
        if rest.startswith("["):
            inner = rest
            j = i
            while "]" not in inner and j + 1 < len(lines):
                j += 1
                inner += " " + lines[j].strip()
            inner = inner[1:inner.index("]")]
            items = [_unquote(x) for x in inner.split(",") if x.strip()]
        else:
            indent = len(line) - len(line.lstrip())
            items = []
            for nxt in lines[i + 1:]:
                if not nxt.strip():
                    continue
                nind = len(nxt) - len(nxt.lstrip())
                stripped = nxt.strip()
                if nind >= indent and stripped.startswith("- ") and (
                    nind > indent or not items or True
                ):
                    # A list item that belongs to accepted_values must not
                    # be a mapping (no "key:" at its start).
                    item = stripped[2:]
                    if re.match(r"^[A-Za-z_][\w]*:\s", item + " ") and not item.startswith(("'", '"')):
                        break
                    items.append(_unquote(item))
                    continue
                break
        found.append(items)
    return found


_EXPR = re.compile(
    r"expression:\s*(\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'|[^,}\n]+)"
)


def _norm_expr(e):
    e = re.sub(r"\s+", " ", _unquote(e)).strip()
    while e.startswith("(") and e.endswith(")"):
        depth = 0
        balanced = True
        for idx, ch in enumerate(e):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            if depth == 0 and idx < len(e) - 1:
                balanced = False
                break
        if not balanced:
            break
        e = e[1:-1].strip()
    return e


def _scenario(tmp_path, output_yaml, schema, capsys, monkeypatch):
    first = tmp_path / "first"
    second = tmp_path / "second"
    _write_project(first, output_yaml, with_model=True)
    _write_project(second, output_yaml, with_model=False)

    cli = _dmt_cli()
    code, out, err = _run(cli.main, ["apply"], first, capsys, monkeypatch)
    assert code == 0, "dmt apply failed (" + str(code) + "):\n" + out + err

    code, out, err = _run(
        interop_task.main,
        ["import", "warehouse", "--schema", schema, "--out", "models"],
        second, capsys, monkeypatch,
    )
    assert code == 0, "dmt import warehouse failed (" + str(code) + "):\n" + out + err

    written = sorted(p for p in (second / "models").rglob("*.yml") if p.is_file())
    names = sorted(p.name for p in written)
    assert names == ["owner.yml", "stake.yml", "subject.yml"], names

    stake = next(p for p in written if p.name == "stake.yml").read_text()
    assert re.search(r"\bix_q\b", stake), stake

    av = _accepted_values_lists(stake)
    assert av == [["a", "b"]], "accepted_values in stake.yml: " + repr(av) + "\n" + stake

    exprs = [_norm_expr(m.group(1)) for m in _EXPR.finditer(stake)]
    assert exprs == ["q >= 0"], "checks in stake.yml: " + repr(exprs) + "\n" + stake

    code, out, err = _run(
        cli.main, ["plan", "--detailed-exitcode"], second, capsys, monkeypatch
    )
    assert code == 0, "dmt plan --detailed-exitcode (" + str(code) + "):\n" + out + err


def test_cs_rev_005_duckdb(tmp_path, capsys, monkeypatch):
    db_path = str(tmp_path / "first" / "dev.duckdb")
    output_yaml = (
        "{type: duckdb, path: " + json.dumps(db_path) + ", schema: main}"
    )
    _scenario(tmp_path, output_yaml, "main", capsys, monkeypatch)


def test_cs_rev_005_postgres(tmp_path, capsys, monkeypatch):
    dsn = os.environ.get("DMT_TEST_POSTGRES_DSN")
    if not dsn:
        pytest.skip("DMT_TEST_POSTGRES_DSN is not set")
    psycopg = pytest.importorskip("psycopg")
    schema = "dmt_rev005_" + uuid.uuid4().hex[:12]
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute('create schema "' + schema + '"')
    try:
        output_yaml = (
            "{type: postgres, dsn: " + json.dumps(dsn)
            + ", schema: " + json.dumps(schema) + "}"
        )
        _scenario(tmp_path, output_yaml, schema, capsys, monkeypatch)
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute('drop schema if exists "' + schema + '" cascade')