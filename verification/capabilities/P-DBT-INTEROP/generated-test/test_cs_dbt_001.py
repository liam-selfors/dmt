# hotdocs-criterion: sha256:836d7cc4312fe1be995c80ebddfaa9ecb1264b4d91551039e368e535841f2233
"""CS-DBT-001: dbt export carries key and foreign-key tests into sources YAML.

Given a compiled project where orders references customer
When "dmt dbt export --out <dir>" runs
Then <dir> holds a sources YAML whose orders.customer_id column has a
  relationships test to customer.customer_id and whose customer.customer_id
  column has unique and not_null tests
"""

import importlib.util
import json
import re
import sys
from pathlib import Path

import dbt_exporter  # noqa: F401  (module under test, imported as specified)
import dbt_importer  # noqa: F401
import deploy_task  # noqa: F401
import docs_task  # noqa: F401
import interop_task
import project_config  # noqa: F401


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _find_compile_task():
    gen = None
    for p in Path(interop_task.__file__).resolve().parents:
        if p.name == "gen":
            gen = p
            break
    if gen is None:
        return None
    base = gen / "compile-task"
    flat = base / "compile_task.py"
    pkg = base / "compile_task" / "__init__.py"
    if flat.is_file():
        path = flat
    elif pkg.is_file():
        path = pkg
    else:
        return None
    existing = sys.modules.get("compile_task")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "compile_task")


# --------------------------------------------------------------------------
# minimal YAML subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars) -- enough for the exporter's output
# --------------------------------------------------------------------------

def _plain_value(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?\d+", s):
        return int(s)
    return s


def _skip_ws(s, p):
    while p < len(s) and s[p] in " \t":
        p += 1
    return p


def _flow_quoted(s, p):
    q = s[p]
    p += 1
    out = []
    while p < len(s):
        ch = s[p]
        if q == "'" and ch == "'":
            if p + 1 < len(s) and s[p + 1] == "'":
                out.append("'")
                p += 2
                continue
            return "".join(out), p + 1
        if q == '"' and ch == "\\" and p + 1 < len(s):
            out.append(s[p + 1])
            p += 2
            continue
        if q == '"' and ch == '"':
            return "".join(out), p + 1
        out.append(ch)
        p += 1
    return "".join(out), p


def _flow(s, p, stops):
    p = _skip_ws(s, p)
    if p >= len(s):
        return None, p
    ch = s[p]
    if ch == "[":
        p += 1
        items = []
        while True:
            p = _skip_ws(s, p)
            if p >= len(s):
                return items, p
            if s[p] == "]":
                return items, p + 1
            v, p = _flow(s, p, ",]")
            items.append(v)
            p = _skip_ws(s, p)
            if p < len(s) and s[p] == ",":
                p += 1
    if ch == "{":
        p += 1
        m = {}
        while True:
            p = _skip_ws(s, p)
            if p >= len(s):
                return m, p
            if s[p] == "}":
                return m, p + 1
            k, p = _flow(s, p, ":,}")
            p = _skip_ws(s, p)
            v = None
            if p < len(s) and s[p] == ":":
                p += 1
                v, p = _flow(s, p, ",}")
            m[str(k)] = v
            p = _skip_ws(s, p)
            if p < len(s) and s[p] == ",":
                p += 1
    if ch in "'\"":
        return _flow_quoted(s, p)
    start = p
    while p < len(s) and s[p] not in stops:
        p += 1
    return _plain_value(s[start:p]), p


def _scalar(s):
    s = s.strip()
    if not s:
        return None
    if s[0] in "'\"":
        v, p = _flow_quoted(s, 0)
        if s[0] == '"':
            try:
                return json.loads(s)
            except ValueError:
                return v
        return v
    if s[0] in "[{":
        v, _ = _flow(s, 0, "")
        return v
    return _plain_value(s)


def _split_key(c):
    depth = 0
    quote = None
    i = 0
    while i < len(c):
        ch = c[i]
        if quote:
            if ch == quote:
                if quote == "'" and i + 1 < len(c) and c[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and ch == "\\":
                i += 2
                continue
        elif ch in "'\"" and (i == 0 or c[i - 1] in " [{,:"):
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == ":" and depth == 0 and (i + 1 == len(c) or c[i + 1] in " \t"):
            return c[:i].strip(), c[i + 1:].strip()
        i += 1
    return None


def _is_seq_item(c):
    return c == "-" or c.startswith("- ")


def _parse_node(lines, i, indent):
    c = lines[i][1]
    if _is_seq_item(c):
        return _parse_seq(lines, i, indent)
    if _split_key(c) is not None:
        return _parse_map(lines, i, indent)
    return _scalar(c), i + 1


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
        c = lines[i][1]
        rest = c[1:]
        extra = len(rest) - len(rest.lstrip())
        rest = rest.strip()
        if not rest:
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                v, i = _parse_node(lines, i, lines[i][0])
            else:
                v = None
        else:
            col = indent + 1 + extra
            lines[i] = [col, rest]
            v, i = _parse_node(lines, i, col)
        items.append(v)
    return items, i


def _parse_map(lines, i, indent):
    m = {}
    while i < len(lines) and lines[i][0] == indent:
        c = lines[i][1]
        if _is_seq_item(c):
            break
        kv = _split_key(c)
        if kv is None:
            break
        key, val = kv
        i += 1
        if val == "":
            if i < len(lines) and lines[i][0] > indent:
                v, i = _parse_node(lines, i, lines[i][0])
            elif i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
                v, i = _parse_seq(lines, i, indent)
            else:
                v = None
        else:
            block = val[0] in "|>"
            parts = [] if block else [val]
            while i < len(lines) and lines[i][0] > indent:
                parts.append(lines[i][1])
                i += 1
            if block:
                v = "\n".join(parts)
            else:
                v = _scalar(" ".join(parts))
        k = _scalar(key)
        m[str(k)] = v
    return m, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append([indent, stripped])
    if not lines:
        return None
    v, _ = _parse_node(lines, 0, lines[0][0])
    return v


# --------------------------------------------------------------------------
# fixture project
# --------------------------------------------------------------------------

MODEL_YAML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        nullable: false\n"
    "        references: \"ref('customer')\"\n"
)


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project_dir / "models"
    models.mkdir(exist_ok=True)
    (models / "shop.yml").write_text(MODEL_YAML, encoding="utf-8")


def _tests_of(node):
    tests = node.get("data_tests")
    if tests is None:
        tests = node.get("tests")
    return tests or []


def _test_names(tests):
    names = []
    for t in tests:
        if isinstance(t, str):
            names.append(t)
        elif isinstance(t, dict) and len(t) == 1:
            names.append(next(iter(t)))
    return names


def _column(table, name):
    for col in table.get("columns") or []:
        if isinstance(col, dict) and col.get("name") == name:
            return col
    return None


# --------------------------------------------------------------------------
# test
# --------------------------------------------------------------------------

def test_cs_dbt_001_sources_yaml_carries_key_and_relationship_tests(tmp_path, capsys):
    project_dir = tmp_path / "shop"
    _write_project(project_dir)
    proj = str(project_dir.resolve())
    common = ["--project-dir", proj, "--profiles-dir", proj]

    # Given a compiled project
    compile_task = _find_compile_task()
    if compile_task is not None:
        rc = compile_task.main(["compile"] + common)
        out = capsys.readouterr()
        assert rc == 0, "compile failed: " + out.out + out.err

    # When "dmt dbt export --out <dir>" runs
    out_dir = tmp_path / "dbt_out"
    rc = interop_task.main(["dbt", "export", "--out", str(out_dir)] + common)
    captured = capsys.readouterr()
    assert rc == 0, "dbt export failed: " + captured.out + captured.err
    assert out_dir.is_dir(), "export did not create the output directory"

    # Then <dir> holds a sources YAML ...
    yml_files = sorted(out_dir.rglob("*.yml")) + sorted(out_dir.rglob("*.yaml"))
    tables = {}
    for path in yml_files:
        doc = parse_yaml(path.read_text(encoding="utf-8"))
        if not isinstance(doc, dict) or not isinstance(doc.get("sources"), list):
            continue
        for source in doc["sources"]:
            if not isinstance(source, dict):
                continue
            for table in source.get("tables") or []:
                if isinstance(table, dict) and table.get("name"):
                    tables[table["name"]] = table
    assert "orders" in tables and "customer" in tables, (
        "no sources YAML holding orders and customer; files: "
        + repr([str(p.relative_to(out_dir)) for p in yml_files])
    )

    # ... whose customer.customer_id column has unique and not_null tests
    cust_col = _column(tables["customer"], "customer_id")
    assert cust_col is not None, "customer.customer_id column missing"
    cust_names = _test_names(_tests_of(cust_col))
    assert "unique" in cust_names, "customer.customer_id lacks unique: " + repr(cust_names)
    assert "not_null" in cust_names, "customer.customer_id lacks not_null: " + repr(cust_names)

    # ... and whose orders.customer_id column has a relationships test
    #     to customer.customer_id
    ord_col = _column(tables["orders"], "customer_id")
    assert ord_col is not None, "orders.customer_id column missing"
    rels = [
        t["relationships"]
        for t in _tests_of(ord_col)
        if isinstance(t, dict) and "relationships" in t
    ]
    assert rels, "orders.customer_id has no relationships test: " + repr(_tests_of(ord_col))

    to_pattern = re.compile(
        r"source\(\s*['\"][^'\"]+['\"]\s*,\s*['\"]customer['\"]\s*\)"
    )
    matched = False
    for rel in rels:
        if not isinstance(rel, dict):
            continue
        args = rel.get("arguments") if isinstance(rel.get("arguments"), dict) else rel
        to = args.get("to")
        fld = args.get("field")
        if isinstance(to, str) and to_pattern.search(to) and fld == "customer_id":
            matched = True
    assert matched, "no relationships test to customer.customer_id: " + repr(rels)