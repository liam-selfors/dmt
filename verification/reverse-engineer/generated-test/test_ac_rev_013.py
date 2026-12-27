# hotdocs-criterion: sha256:27f605dbb49146af08f3df133884ef77b9921dc6ee45a129cdf73b210e485fda
"""AC-REV-013: value-list checks become accepted_values (R-REV-011)."""
import importlib.util
import re
import sys
import types
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_MT_CACHE = []


def _is_mt(mod):
    return (
        isinstance(mod, types.ModuleType)
        and hasattr(mod, "manifest_from_dict")
        and hasattr(mod, "Manifest")
    )


def _candidate_paths():
    roots = []
    try:
        here = Path(reverse_engineer.__file__).resolve()
        roots.extend(here.parents)
    except Exception:
        pass
    try:
        roots.extend([Path.cwd()] + list(Path.cwd().parents))
    except Exception:
        pass
    out = []
    for p in roots:
        bases = []
        if p.name == "gen":
            bases.append(p / "manifest-types")
        bases.append(p / "gen" / "manifest-types")
        for base in bases:
            flat = base / "manifest_types.py"
            pkg = base / "manifest_types" / "__init__.py"
            if flat.is_file():
                out.append(flat)
            elif pkg.is_file():
                out.append(pkg)
    return out


def get_mt():
    if _MT_CACHE:
        return _MT_CACHE[0]
    mod = None
    existing = sys.modules.get("manifest_types")
    if _is_mt(existing):
        mod = existing
    if mod is None:
        for v in list(vars(reverse_engineer).values()):
            if _is_mt(v):
                mod = v
                break
    if mod is None:
        paths = _candidate_paths()
        if not paths:
            raise RuntimeError("manifest-types module not found")
        mod = load_module(paths[0], "manifest_types")
    _MT_CACHE.append(mod)
    return mod


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Minimal YAML reader (no third-party packages allowed)
# ---------------------------------------------------------------------------

_ESC = {
    "0": "\0", "a": "\a", "b": "\b", "t": "\t", "\t": "\t", "n": "\n",
    "v": "\v", "f": "\f", "r": "\r", "e": "\x1b", " ": " ", '"': '"',
    "/": "/", "\\": "\\", "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029",
}

_INT_RE = re.compile(r"^[-+]?(0|[1-9][0-9_]*)$")
_FLOAT_RE = re.compile(r"^[-+]?(\.[0-9]+|[0-9][0-9_]*(\.[0-9_]*)?)([eE][-+]?[0-9]+)?$")


def _quoted(s, i):
    q = s[i]
    i += 1
    out = []
    while i < len(s):
        c = s[i]
        if q == "'":
            if c == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
            out.append(c)
            i += 1
        else:
            if c == '"':
                return "".join(out), i + 1
            if c == "\\":
                e = s[i + 1]
                i += 2
                if e in _ESC:
                    out.append(_ESC[e])
                elif e == "x":
                    out.append(chr(int(s[i:i + 2], 16)))
                    i += 2
                elif e == "u":
                    out.append(chr(int(s[i:i + 4], 16)))
                    i += 4
                elif e == "U":
                    out.append(chr(int(s[i:i + 8], 16)))
                    i += 8
                else:
                    out.append(e)
                continue
            out.append(c)
            i += 1
    raise ValueError("unterminated quoted scalar: " + repr(s))


def _plain(t):
    t = t.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if _INT_RE.match(t):
        return int(t.replace("_", ""))
    if re.match(r"^0x[0-9a-fA-F]+$", t):
        return int(t, 16)
    if re.match(r"^0o[0-7]+$", t):
        return int(t[2:], 8)
    if _FLOAT_RE.match(t) and ("." in t or "e" in t or "E" in t):
        return float(t.replace("_", ""))
    if t in (".inf", ".Inf", ".INF", "+.inf"):
        return float("inf")
    if t in ("-.inf", "-.Inf", "-.INF"):
        return float("-inf")
    if t in (".nan", ".NaN", ".NAN"):
        return float("nan")
    return t


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _flow(s, i, in_map=False):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "[":
        i += 1
        out = []
        while True:
            i = _skip_ws(s, i)
            if s[i] == "]":
                return out, i + 1
            v, i = _flow(s, i)
            out.append(v)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
            elif s[i] != "]":
                raise ValueError("bad flow sequence: " + repr(s))
    if c == "{":
        i += 1
        out = {}
        while True:
            i = _skip_ws(s, i)
            if s[i] == "}":
                return out, i + 1
            k, i = _flow(s, i, in_map=True)
            i = _skip_ws(s, i)
            v = None
            if i < len(s) and s[i] == ":":
                i += 1
                i = _skip_ws(s, i)
                if s[i] not in ",}":
                    v, i = _flow(s, i, in_map=True)
            out[k] = v
            i = _skip_ws(s, i)
            if s[i] == ",":
                i += 1
            elif s[i] != "}":
                raise ValueError("bad flow mapping: " + repr(s))
    if c in "'\"":
        return _quoted(s, i)
    j = i
    while j < len(s):
        ch = s[j]
        if ch in ",]}":
            break
        if ch == ":" and (j + 1 == len(s) or s[j + 1] in " ,]}"):
            break
        j += 1
    return _plain(s[i:j]), j


def _scalar(t):
    t = t.strip()
    if not t:
        return None
    if t[0] in "'\"":
        v, _ = _quoted(t, 0)
        return v
    if t[0] in "[{":
        v, _ = _flow(t, 0)
        return v
    k = t.find(" #")
    if k >= 0:
        t = t[:k]
    return _plain(t)


def _is_seq_line(text):
    return text == "-" or text.startswith("- ")


def _key_split(text):
    if _is_seq_line(text) or not text:
        return None
    if text[0] in "[{":
        return None
    if text[0] in "'\"":
        try:
            key, j = _quoted(text, 0)
        except (ValueError, IndexError):
            return None
        j = _skip_ws(text, j)
        if j < len(text) and text[j] == ":" and (j + 1 == len(text) or text[j + 1] == " "):
            return key, text[j + 1:].strip()
        return None
    for j, ch in enumerate(text):
        if ch == ":" and (j + 1 == len(text) or text[j + 1] == " "):
            key = _plain(text[:j].rstrip())
            rest = text[j + 1:].strip()
            if rest.startswith("#"):
                rest = ""
            return key, rest
        if ch == "#" and j > 0 and text[j - 1] == " ":
            return None
    return None


class _Yaml:
    def __init__(self, text):
        self.lines = []
        for raw in text.splitlines():
            s = raw.rstrip()
            st = s.lstrip(" ")
            if not st or st.startswith("#") or st in ("---", "...") or st.startswith("%"):
                continue
            if st.startswith("--- "):
                st = st[4:]
            self.lines.append([len(s) - len(st), st])
        self.i = 0

    def parse(self):
        if not self.lines:
            return None
        return self.block(self.lines[0][0])

    def more(self):
        return self.i < len(self.lines)

    def block(self, ind):
        ln = self.lines[self.i]
        if _is_seq_line(ln[1]):
            return self.seq(ind)
        if _key_split(ln[1]) is not None:
            return self.mapping(ind)
        self.i += 1
        return _scalar(self.cont(ln[1], ind - 1))

    def cont(self, text, ind):
        pieces = [text]
        while self.more() and self.lines[self.i][0] > ind:
            pieces.append(self.lines[self.i][1])
            self.i += 1
        out = pieces[0]
        for p in pieces[1:]:
            stripped = out.rstrip()
            bs = len(stripped) - len(stripped.rstrip("\\"))
            if out.lstrip().startswith('"') and bs % 2 == 1:
                out = stripped[:-1] + p
            else:
                out = out + " " + p
        return out

    def block_scalar(self, head, ind):
        rows = []
        while self.more() and self.lines[self.i][0] > ind:
            rows.append(self.lines[self.i])
            self.i += 1
        if not rows:
            return ""
        base = min(r[0] for r in rows)
        if head[0] == "|":
            body = "\n".join(" " * (r[0] - base) + r[1] for r in rows)
        else:
            body = " ".join(r[1] for r in rows)
        if "-" in head:
            return body
        return body + "\n"

    def value(self, rest, ind):
        if rest[:1] in ("|", ">") and re.match(r"^[|>][-+0-9]*$", rest):
            return self.block_scalar(rest, ind)
        return _scalar(self.cont(rest, ind))

    def seq(self, ind):
        res = []
        while self.more() and self.lines[self.i][0] == ind and _is_seq_line(self.lines[self.i][1]):
            ln = self.lines[self.i]
            if ln[1] == "-":
                self.i += 1
                if self.more() and self.lines[self.i][0] > ind:
                    res.append(self.block(self.lines[self.i][0]))
                else:
                    res.append(None)
                continue
            rest = ln[1][2:]
            st = rest.lstrip(" ")
            newind = ind + 2 + (len(rest) - len(st))
            ln[0] = newind
            ln[1] = st
            if _is_seq_line(st) or _key_split(st) is not None:
                res.append(self.block(newind))
            else:
                self.i += 1
                res.append(self.value(st, ind))
        return res

    def mapping(self, ind):
        res = {}
        while self.more() and self.lines[self.i][0] == ind:
            ln = self.lines[self.i]
            ks = _key_split(ln[1])
            if ks is None:
                break
            key, rest = ks
            self.i += 1
            if rest == "":
                if self.more() and (
                    self.lines[self.i][0] > ind
                    or (self.lines[self.i][0] == ind and _is_seq_line(self.lines[self.i][1]))
                ):
                    res[key] = self.block(self.lines[self.i][0])
                else:
                    res[key] = None
            else:
                res[key] = self.value(rest, ind)
        return res


def yaml_load(text):
    return _Yaml(text).parse()


# ---------------------------------------------------------------------------
# Catalog builders
# ---------------------------------------------------------------------------


def col(name, nullable=True, default=None, accepted_values=None, meta=None):
    return {
        "name": name,
        "type": "string",
        "nullable": nullable,
        "default": default,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": accepted_values,
        "meta": meta or {},
        "renamed_from": None,
    }


def chk(name, expression):
    return {"name": name, "expression": expression, "enforcement": "auto"}


def node(schema, name, columns, checks):
    return {
        "unique_id": "table." + schema + "." + name,
        "resource_type": "table",
        "package": None,
        "name": name,
        "database": None,
        "schema": schema,
        "source_name": None,
        "description": "",
        "subject_area": None,
        "tags": [],
        "owner": None,
        "meta": {},
        "columns": columns,
        "primary_key": None,
        "unique_keys": [],
        "foreign_keys": [],
        "checks": checks,
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _metadata(mt):
    fn = getattr(mt, "new_metadata", None)
    if fn is not None:
        return fn()
    return {
        "dmt_schema_version": 1,
        "dmt_version": "0.0.0",
        "generated_at": "2026-11-16T10:00:00Z",
        "invocation_id": "x",
    }


def catalog(adapter, n):
    mt = get_mt()
    d = {
        "metadata": _metadata(mt),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": adapter,
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {n["unique_id"]: n},
    }
    return mt.manifest_from_dict(d)


def entity_of(files):
    assert len(files) == 1, files
    text = list(files.values())[0]
    data = yaml_load(text)
    ents = data["entities"]
    assert len(ents) == 1, text
    return ents[0]


def column(entity, name):
    found = [c for c in entity["columns"] if c["name"] == name]
    assert len(found) == 1, entity["columns"]
    return found[0]


def checks_of(entity):
    return [(c.get("name"), c["expression"]) for c in (entity.get("checks") or [])]


def shop_t(checks):
    return catalog("postgres", node("shop", "t", [col("k"), col("m"), col("n")], checks))


def test_only_m_takes_accepted_values():
    k_expr = "((k)::text <> 'a'::text)"
    m_expr = "((m)::text = ANY ((ARRAY['a'::character varying, 'b'::character varying])::text[]))"
    n_expr = "(n = ANY (ARRAY['a'::text, NULL::text]))"
    chosen_expr = "(n = ANY (ARRAY['a'::text, 'b'::text]))"
    cat = shop_t([
        chk("ck_t_k_values", k_expr),
        chk("CK_T_M_VALUES", m_expr),
        chk("ck_t_n_values", n_expr),
        chk("chosen", chosen_expr),
    ])
    ent = entity_of(reverse_engineer.to_model_files(cat))
    assert column(ent, "m").get("accepted_values") == ["a", "b"]
    assert column(ent, "k").get("accepted_values") is None
    assert column(ent, "n").get("accepted_values") is None
    assert checks_of(ent) == [
        ("ck_t_k_values", k_expr),
        ("ck_t_n_values", n_expr),
        ("chosen", chosen_expr),
    ]


def test_non_value_lists_stay_checks():
    for expr in [
        "((n)::text <> ALL ((ARRAY['a'::character varying])::text[]))",
        "(lower(n) = 'a'::text)",
        "(k = 'a'::text)",
        "(n = 'abc'::character varying(2))",
    ]:
        ent = entity_of(reverse_engineer.to_model_files(shop_t([chk("ck_t_n_values", expr)])))
        for name in ("k", "m", "n"):
            assert column(ent, name).get("accepted_values") is None, expr
        assert checks_of(ent) == [("ck_t_n_values", expr)], expr


def test_names_ignored_without_keep_constraint_names():
    n = node(
        "main",
        "t",
        [col("k"), col("order")],
        [
            chk("t_k_check", "k IN ('new', 'vip')"),
            chk("t_k_check", "k IN ('new')"),
            chk("t_order_check", "\"order\" IN ('x')"),
        ],
    )
    files = reverse_engineer.to_model_files(catalog("duckdb", n), keep_constraint_names=False)
    ent = entity_of(files)
    assert column(ent, "k").get("accepted_values") == ["new", "vip"]
    assert column(ent, "order").get("accepted_values") == ["x"]
    assert ent.get("checks") == [{"expression": "k IN ('new')"}]


def _shop_o(expr):
    c = col(
        "status",
        nullable=False,
        default="'new'",
        accepted_values=["new", "it's paid"],
        meta={"enum_type": "shop.order_status"},
    )
    return catalog("postgres", node("shop", "o", [c], [chk("ck_o_status_values", expr)]))


EXPECTED_STATUS = {
    "name": "status",
    "type": "string",
    "accepted_values": ["new", "it's paid"],
    "nullable": False,
    "default": "'new'",
}


def test_enum_check_with_same_labels_is_dropped():
    expr = "(status = ANY (ARRAY['new'::shop.order_status, 'it''s paid'::shop.order_status]))"
    ent = entity_of(reverse_engineer.to_model_files(_shop_o(expr)))
    assert column(ent, "status") == EXPECTED_STATUS
    assert "checks" not in ent


def test_enum_check_with_other_labels_is_kept():
    expr = "(status = 'new'::shop.order_status)"
    ent = entity_of(reverse_engineer.to_model_files(_shop_o(expr)))
    assert column(ent, "status") == EXPECTED_STATUS
    assert checks_of(ent) == [("ck_o_status_values", expr)]


def test_truncated_name_matches():
    tname = "t" * 70
    cname = ("ck_" + tname + "_k_values")[:63]
    assert len(cname) == 63
    n = node("shop", tname, [col("k")], [chk(cname, "(k = ANY (ARRAY['a'::text, 'b'::text]))")])
    ent = entity_of(reverse_engineer.to_model_files(catalog("postgres", n)))
    assert column(ent, "k").get("accepted_values") == ["a", "b"]
    assert "checks" not in ent