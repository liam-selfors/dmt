# hotdocs-criterion: sha256:e16f7f4ae15d60d2d19db7a6eecc689fbf0fdbbb6456c76a461442099a59cc67
"""CS-REV-002: `dmt import ddl --dialect postgres` writes model files for
customer and orders, and orders declares a foreign key on customer_id that
references ref('customer'), inline on the column or in foreign_keys."""

import json
import os
import re

import catalog_introspector  # noqa: F401
import connectors  # noqa: F401
import ddl_importer  # noqa: F401
import diff_engine  # noqa: F401
import interop_task
import reverse_engineer  # noqa: F401


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# A small YAML-subset reader (no third-party packages may be imported).
# ---------------------------------------------------------------------------

def _strip_comment(line):
    out = []
    quote = None
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if quote:
            out.append(c)
            if quote == "'" and c == "'":
                if i + 1 < n and line[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                if i + 1 < n:
                    out.append(line[i + 1])
                    i += 2
                    continue
            elif quote == '"' and c == '"':
                quote = None
        else:
            if c == "#" and (i == 0 or line[i - 1] in " \t"):
                break
            if c in "'\"":
                prev = "".join(out).rstrip(" \t")
                if not prev or prev[-1] in "[{,:-" or (out and out[-1] in " \t" and not prev):
                    quote = c
                elif out and out[-1] in " \t" and prev and prev[-1] in "[{,:-":
                    quote = c
            out.append(c)
        i += 1
    return "".join(out).rstrip()


def _read_quoted(s, i):
    q = s[i]
    i += 1
    buf = []
    while i < len(s):
        c = s[i]
        if q == "'":
            if c == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    buf.append("'")
                    i += 2
                    continue
                return "".join(buf), i + 1
            buf.append(c)
            i += 1
        else:
            if c == "\\" and i + 1 < len(s):
                e = s[i + 1]
                buf.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"', "'": "'", "/": "/"}.get(e, e))
                i += 2
                continue
            if c == '"':
                return "".join(buf), i + 1
            buf.append(c)
            i += 1
    raise ValueError("unterminated quoted scalar: " + repr(s))


def _plain(text):
    t = text.strip()
    if t in ("null", "~", ""):
        return None
    if t == "true":
        return True
    if t == "false":
        return False
    if re.fullmatch(r"-?\d+", t):
        return int(t)
    return t


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _flow(s, i, key=False):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "[":
        i += 1
        items = []
        while True:
            i = _skip_ws(s, i)
            if s[i] == "]":
                return items, i + 1
            v, i = _flow(s, i)
            items.append(v)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
    if c == "{":
        i += 1
        d = {}
        while True:
            i = _skip_ws(s, i)
            if s[i] == "}":
                return d, i + 1
            k, i = _flow(s, i, key=True)
            i = _skip_ws(s, i)
            if s[i] == ":":
                i += 1
                v, i = _flow(s, i)
            else:
                v = None
            d[k] = v
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
    if c in "'\"":
        return _read_quoted(s, i)
    start = i
    while i < len(s):
        ch = s[i]
        if ch in ",]}":
            break
        if key and ch == ":" and (i + 1 >= len(s) or s[i + 1] in " ,}"):
            break
        i += 1
    return _plain(s[start:i]), i


def _scalar(text):
    t = text.strip()
    if t.startswith("[") or t.startswith("{"):
        v, _ = _flow(t, 0)
        return v
    if t[:1] in ("'", '"'):
        v, _ = _read_quoted(t, 0)
        return v
    return _plain(t)


def _split_key(s):
    if s.startswith("[") or s.startswith("{"):
        return None
    if s[:1] in ("'", '"'):
        try:
            k, j = _read_quoted(s, 0)
        except ValueError:
            return None
        j = _skip_ws(s, j)
        if j < len(s) and s[j] == ":" and (j + 1 == len(s) or s[j + 1] in " \t"):
            return k, s[j + 1:].strip()
        return None
    for j, ch in enumerate(s):
        if ch == ":" and (j + 1 == len(s) or s[j + 1] in " \t"):
            return s[:j].strip(), s[j + 1:].strip()
    return None


def _is_seq(s):
    return s == "-" or s.startswith("- ")


class _Yaml(object):
    def __init__(self, text):
        self.lines = text.splitlines()
        self.i = 0

    def peek(self):
        while self.i < len(self.lines):
            s = _strip_comment(self.lines[self.i])
            st = s.strip()
            if st == "" or st in ("---", "...") or (s.startswith("%")):
                self.i += 1
                continue
            return len(s) - len(s.lstrip(" ")), st
        return None

    def node(self):
        p = self.peek()
        if p is None:
            return None
        ind, s = p
        if _is_seq(s):
            return self.seq(ind)
        if _split_key(s) is not None:
            return self.mapping(ind)
        self.i += 1
        return _scalar(s)

    def seq(self, ind):
        items = []
        while True:
            p = self.peek()
            if p is None or p[0] != ind or not _is_seq(p[1]):
                return items
            s = p[1]
            rest = s[1:].lstrip()
            if rest == "":
                self.i += 1
                q = self.peek()
                items.append(self.node() if q is not None and q[0] > ind else None)
            else:
                col = ind + (len(s) - len(rest))
                self.lines[self.i] = " " * col + rest
                items.append(self.node())

    def block_scalar(self, ind, style):
        buf = []
        while self.i < len(self.lines):
            raw = self.lines[self.i]
            if raw.strip() == "":
                buf.append("")
                self.i += 1
                continue
            r_ind = len(raw) - len(raw.lstrip(" "))
            if r_ind <= ind:
                break
            buf.append(raw)
            self.i += 1
        while buf and buf[-1] == "":
            buf.pop()
        nonblank = [b for b in buf if b.strip()]
        cut = min((len(b) - len(b.lstrip(" ")) for b in nonblank), default=0)
        body = [b[cut:] for b in buf]
        sep = "\n" if style.startswith("|") else " "
        return sep.join(body)

    def mapping(self, ind):
        d = {}
        while True:
            p = self.peek()
            if p is None or p[0] != ind or _is_seq(p[1]):
                return d
            kv = _split_key(p[1])
            if kv is None:
                return d
            self.i += 1
            k, rest = kv
            if rest == "":
                q = self.peek()
                if q is not None and (q[0] > ind or (q[0] == ind and _is_seq(q[1]))):
                    d[k] = self.node()
                else:
                    d[k] = None
            elif rest[:1] in ("|", ">"):
                d[k] = self.block_scalar(ind, rest)
            else:
                d[k] = _scalar(rest)


def parse_model_file(text):
    try:
        return json.loads(text)
    except ValueError:
        pass
    return _Yaml(text).node()


# ---------------------------------------------------------------------------

DDL = (
    "CREATE TABLE customer (\n"
    "    id BIGINT PRIMARY KEY,\n"
    "    email VARCHAR(320) NOT NULL\n"
    ");\n"
    "\n"
    "CREATE TABLE orders (\n"
    "    id BIGINT PRIMARY KEY,\n"
    "    customer_id BIGINT NOT NULL,\n"
    "    amount NUMERIC(12,2),\n"
    "    FOREIGN KEY (customer_id) REFERENCES customer (id)\n"
    ");\n"
)

REF_CUSTOMER = re.compile(r"\s*ref\(\s*(['\"])customer\1\s*\)\s*")


def _write_project(project_dir):
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\nconfig-version: 1\n")
    db_path = os.path.join(project_dir, "dev.duckdb")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + json.dumps(db_path) + "\n"
            "      schema: main\n"
        )


def _is_ref_customer(value):
    return isinstance(value, str) and REF_CUSTOMER.fullmatch(value) is not None


def test_cs_rev_002_import_ddl_declares_entities_and_foreign_key(tmp_path, capsys):
    project_dir = str(tmp_path)
    _write_project(project_dir)
    ddl_file = os.path.join(project_dir, "schema.sql")
    with open(ddl_file, "w") as fh:
        fh.write(DDL)

    code = interop_task.main([
        "import", "ddl", "--dialect", "postgres", ddl_file,
        "--out", "models/imported",
        "--project-dir", project_dir, "--profiles-dir", project_dir,
    ])
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert code == 0, "import ddl exited " + repr(code) + ":\n" + output

    out_dir = os.path.join(project_dir, "models", "imported")
    assert os.path.isdir(out_dir), "no output directory written:\n" + output

    files = []
    for root, _dirs, names in os.walk(out_dir):
        for name in names:
            if name.endswith(".yml") or name.endswith(".yaml"):
                files.append(os.path.join(root, name))
    assert files, "no model files written under models/imported:\n" + output

    entities = {}
    for path in sorted(files):
        with open(path) as fh:
            text = fh.read()
        data = parse_model_file(text)
        assert isinstance(data, dict), "model file is not a mapping: " + path + "\n" + text
        for entity in data.get("entities") or []:
            assert isinstance(entity, dict), "entity is not a mapping in " + path
            name = entity.get("name")
            assert isinstance(name, str), "entity without a name in " + path
            entities[name.lower()] = (entity, path, text)

    assert "customer" in entities, "no customer entity declared; found " + repr(sorted(entities))
    assert "orders" in entities, "no orders entity declared; found " + repr(sorted(entities))

    orders, orders_path, orders_text = entities["orders"]

    inline_ok = False
    for column in orders.get("columns") or []:
        if not isinstance(column, dict):
            continue
        cname = column.get("name")
        if isinstance(cname, str) and cname.lower() == "customer_id" and _is_ref_customer(column.get("references")):
            inline_ok = True

    list_ok = False
    for fk in orders.get("foreign_keys") or []:
        if not isinstance(fk, dict):
            continue
        cols = fk.get("columns")
        if isinstance(cols, list) and [str(c).lower() for c in cols] == ["customer_id"] and _is_ref_customer(fk.get("references")):
            list_ok = True

    assert inline_ok or list_ok, (
        "orders declares no foreign key on customer_id referencing ref('customer') in "
        + orders_path + ":\n" + orders_text
    )