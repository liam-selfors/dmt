# hotdocs-criterion: sha256:265f13d5bb95ab41ae6537c04431b1c01c6933aad1aeef04edfab6a6342d9ce4
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import reverse_engineer


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    if (base / "manifest_types.py").is_file():
        path = base / "manifest_types.py"
    else:
        path = base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f is not None and Path(f).resolve() == path.resolve():
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# a minimal YAML reader (no third-party packages)
# ---------------------------------------------------------------------------

_INT_RE = re.compile(r"^[-+]?[0-9]+$")
_FLOAT_RE = re.compile(r"^[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?$")


def _plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if _INT_RE.match(s):
        return int(s)
    if _FLOAT_RE.match(s):
        return float(s)
    return s


def _unquote(s):
    s = s.strip()
    if s.startswith("'") and s.endswith("'") and len(s) >= 2:
        return s[1:-1].replace("''", "'")
    if s.startswith('"') and s.endswith('"') and len(s) >= 2:
        try:
            return json.loads(s)
        except ValueError:
            return s[1:-1]
    return s


def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if quote == "'" and c == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                i += 2
                continue
            elif quote == '"' and c == '"':
                quote = None
        else:
            if c in ("'", '"') and (i == 0 or text[i - 1] in " \t[{,:-"):
                quote = c
            elif c == "#" and (i == 0 or text[i - 1] in " \t"):
                return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _split_key(text):
    """Return (key, rest) if text is 'key: rest', else None."""
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if quote == "'" and c == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                i += 2
                continue
            elif quote == '"' and c == '"':
                quote = None
        else:
            if c in ("'", '"') and i == 0:
                quote = c
            elif c in "[{" and i == 0:
                return None
            elif c == ":" and (i + 1 == len(text) or text[i + 1] in " \t"):
                return text[:i].strip(), text[i + 1:].strip()
        i += 1
    return None


class _Flow:
    def __init__(self, s):
        self.s = s
        self.i = 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t\r\n":
            self.i += 1

    def value(self, in_map=False):
        self.ws()
        c = self.s[self.i]
        if c == "[":
            self.i += 1
            out = []
            self.ws()
            if self.s[self.i] == "]":
                self.i += 1
                return out
            while True:
                out.append(self.value())
                self.ws()
                if self.s[self.i] == ",":
                    self.i += 1
                    self.ws()
                    if self.s[self.i] == "]":
                        self.i += 1
                        return out
                    continue
                if self.s[self.i] == "]":
                    self.i += 1
                    return out
                raise ValueError("bad flow sequence: " + self.s)
        if c == "{":
            self.i += 1
            out = {}
            self.ws()
            if self.s[self.i] == "}":
                self.i += 1
                return out
            while True:
                k = self.value(in_map=True)
                self.ws()
                if self.s[self.i] != ":":
                    raise ValueError("bad flow mapping: " + self.s)
                self.i += 1
                v = self.value()
                out[k] = v
                self.ws()
                if self.s[self.i] == ",":
                    self.i += 1
                    self.ws()
                    if self.s[self.i] == "}":
                        self.i += 1
                        return out
                    continue
                if self.s[self.i] == "}":
                    self.i += 1
                    return out
                raise ValueError("bad flow mapping: " + self.s)
        if c == "'":
            j = self.i + 1
            while True:
                if self.s[j] == "'":
                    if j + 1 < len(self.s) and self.s[j + 1] == "'":
                        j += 2
                        continue
                    break
                j += 1
            raw = self.s[self.i:j + 1]
            self.i = j + 1
            return _unquote(raw)
        if c == '"':
            j = self.i + 1
            while self.s[j] != '"':
                if self.s[j] == "\\":
                    j += 1
                j += 1
            raw = self.s[self.i:j + 1]
            self.i = j + 1
            return _unquote(raw)
        j = self.i
        depth = 0
        while j < len(self.s):
            ch = self.s[j]
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            elif depth <= 0 and ch in ",]}":
                break
            elif depth <= 0 and in_map and ch == ":" and (j + 1 == len(self.s) or self.s[j + 1] in " \t"):
                break
            j += 1
        raw = self.s[self.i:j]
        self.i = j
        return _plain(raw)


def _inline(s):
    s = s.strip()
    if s.startswith("[") or s.startswith("{"):
        return _Flow(s).value()
    if (s.startswith("'") or s.startswith('"')):
        return _unquote(s)
    return _plain(s)


def parse_yaml(text):
    raw_lines = text.splitlines()
    lines = []
    for raw in raw_lines:
        stripped = _strip_comment(raw)
        if not stripped.strip():
            continue
        if stripped.strip() in ("---", "..."):
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append([indent, stripped.strip()])

    def block(i, indent):
        if lines[i][1] == "-" or lines[i][1].startswith("- "):
            return seq(i, indent)
        if _split_key(lines[i][1]) is None:
            return _inline(lines[i][1]), i + 1
        return mapping(i, indent)

    def seq(i, indent):
        out = []
        while i < len(lines) and lines[i][0] == indent and (lines[i][1] == "-" or lines[i][1].startswith("- ")):
            text = lines[i][1]
            rest = text[1:].lstrip(" ")
            if rest == "":
                i += 1
                if i < len(lines) and lines[i][0] > indent:
                    v, i = block(i, lines[i][0])
                else:
                    v = None
                out.append(v)
            else:
                new_indent = indent + (len(text) - len(rest))
                lines[i] = [new_indent, rest]
                v, i = block(i, new_indent)
                out.append(v)
        return out, i

    def mapping(i, indent):
        out = {}
        while i < len(lines) and lines[i][0] == indent and not (lines[i][1] == "-" or lines[i][1].startswith("- ")):
            kv = _split_key(lines[i][1])
            if kv is None:
                raise ValueError("cannot parse line: " + lines[i][1])
            key = _inline(kv[0])
            rest = kv[1]
            i += 1
            if rest in ("|", "|-", "|+", ">", ">-", ">+"):
                parts = []
                while i < len(lines) and lines[i][0] > indent:
                    parts.append(lines[i][1])
                    i += 1
                joiner = "\n" if rest.startswith("|") else " "
                out[key] = joiner.join(parts)
            elif rest != "":
                out[key] = _inline(rest)
            else:
                if i < len(lines) and (
                    lines[i][0] > indent
                    or (lines[i][0] == indent and (lines[i][1] == "-" or lines[i][1].startswith("- ")))
                ):
                    out[key], i = block(i, lines[i][0])
                else:
                    out[key] = None
        return out, i

    if not lines:
        return None
    value, _ = block(0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# fixture
# ---------------------------------------------------------------------------

def _column(name, nullable):
    return {"name": name, "type": "bigint", "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _node(schema, name, columns, primary_key, foreign_keys):
    return {"unique_id": "table." + schema + "." + name, "resource_type": "table",
            "package": schema, "name": name, "database": None, "schema": schema,
            "source_name": None, "description": "", "subject_area": None, "tags": [],
            "owner": None, "meta": {}, "columns": columns, "primary_key": primary_key,
            "unique_keys": [], "foreign_keys": foreign_keys, "checks": [], "indexes": [],
            "physical": {}, "grants": [], "renamed_from": None, "original_file_path": None}


def _catalog(mt):
    customer = _node(
        "core", "customer",
        [_column("id", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "core", "orders",
        [_column("id", False), _column("customer_id", False), _column("missing_id", True)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            {"name": "fk_o", "columns": ["customer_id"],
             "ref_unique_id": "table.core.customer", "referenced_columns": ["id"],
             "on_delete": "cascade", "on_update": "no_action",
             "cardinality": "many_to_one", "optional": False, "enforcement": "auto"},
            {"name": "fk_m", "columns": ["missing_id"],
             "ref_unique_id": "table.other.missing", "referenced_columns": ["id"],
             "on_delete": "no_action", "on_update": "no_action",
             "cardinality": "many_to_one", "optional": True, "enforcement": "auto"},
        ],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.customer": customer,
            "table.core.orders": orders,
        },
    }
    return mt.manifest_from_dict(d)


# ---------------------------------------------------------------------------
# test
# ---------------------------------------------------------------------------

def test_ac_rev_002_foreign_keys_written_with_ref_and_actions():
    mt = _manifest_types()
    catalog = _catalog(mt)

    files = reverse_engineer.to_model_files(catalog)
    assert isinstance(files, dict)

    normalized = {str(k).replace(os.sep, "/").replace("\\", "/"): v for k, v in files.items()}
    assert "core/orders.yml" in normalized, sorted(normalized)
    doc = parse_yaml(normalized["core/orders.yml"])
    assert isinstance(doc, dict), doc

    entities = doc.get("entities") or []
    orders = [e for e in entities if isinstance(e, dict) and e.get("name") == "orders"]
    assert len(orders) == 1, entities
    fks = orders[0].get("foreign_keys")
    assert isinstance(fks, list), orders[0]
    assert len(fks) == 2, fks

    expected = {"name": "fk_o", "columns": ["customer_id"], "references": "ref('customer')",
                "referenced_columns": ["id"], "on_delete": "cascade"}
    assert expected in fks, fks

    others = [fk for fk in fks if fk != expected]
    assert len(others) == 1, fks
    assert others[0].get("references") == "ref('missing')", others[0]