# hotdocs-criterion: sha256:34f99e6523f00f37e6768145e17da169b3256c1d125712d062c47210cf4e5087
"""AC-REV-002: foreign keys are written with ref('<target name>') and their options.

Given a catalog with core.customer and core.orders whose foreign key
fk_o [customer_id] -> table.core.customer [id] has on_delete cascade, and a
foreign key to table.other.missing, when to_model_files is called, the
orders entity foreign_keys are
[{"name": "fk_o", "columns": ["customer_id"], "references": "ref('customer')",
  "referenced_columns": ["id"], "on_delete": "cascade"}, and one referencing
ref('missing')].
"""

import importlib.util
import json
import os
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


def _gen_dir():
    return next(
        p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen"
    )


def _load_manifest_types():
    gen = _gen_dir()
    candidates = [gen / "manifest-types" / "manifest_types.py",
                  gen / "manifest-types" / "manifest_types" / "__init__.py"]
    repo_root = gen.parent
    repo_gen = repo_root / "gen" / "manifest-types"
    candidates = [repo_gen / "manifest_types.py",
                  repo_gen / "manifest_types" / "__init__.py"] + candidates
    path = next(p for p in candidates if p.is_file())
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# a small YAML-subset reader (no third-party packages)
# ---------------------------------------------------------------------------

def _strip_inline_comment(s):
    quote = None
    i = 0
    while i < len(s):
        c = s[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                if quote == "'" and i + 1 < len(s) and s[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if c in ("'", '"') and (i == 0 or s[i - 1] in " \t[{,:"):
                quote = c
            elif c == "#" and (i == 0 or s[i - 1] in " \t"):
                return s[:i].rstrip()
        i += 1
    return s


def _plain(tok):
    t = tok.strip()
    if t in ("", "~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    try:
        return int(t)
    except ValueError:
        pass
    return t


def _read_quoted(s, i):
    q = s[i]
    j = i + 1
    if q == '"':
        while j < len(s):
            if s[j] == "\\":
                j += 2
                continue
            if s[j] == '"':
                return json.loads(s[i:j + 1]), j + 1
            j += 1
        raise ValueError("unterminated double-quoted scalar: " + repr(s))
    out = []
    while j < len(s):
        if s[j] == "'":
            if j + 1 < len(s) and s[j + 1] == "'":
                out.append("'")
                j += 2
                continue
            return "".join(out), j + 1
        out.append(s[j])
        j += 1
    raise ValueError("unterminated single-quoted scalar: " + repr(s))


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t\r\n":
        i += 1
    return i


def _flow_value(s, i, stops):
    i = _skip_ws(s, i)
    if i < len(s) and s[i] == "[":
        return _flow_seq(s, i)
    if i < len(s) and s[i] == "{":
        return _flow_map(s, i)
    if i < len(s) and s[i] in ("'", '"'):
        v, j = _read_quoted(s, i)
        return v, j
    j = i
    depth = 0
    while j < len(s):
        c = s[j]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth == 0 and c in stops:
            if c == ":" and not (j + 1 >= len(s) or s[j + 1] in " \t,]}"):
                j += 1
                continue
            break
        j += 1
    return _plain(s[i:j]), j


def _flow_seq(s, i):
    assert s[i] == "["
    i += 1
    out = []
    while True:
        i = _skip_ws(s, i)
        if i >= len(s):
            raise ValueError("unterminated flow sequence: " + repr(s))
        if s[i] == "]":
            return out, i + 1
        v, i = _flow_value(s, i, ",]")
        out.append(v)
        i = _skip_ws(s, i)
        if i < len(s) and s[i] == ",":
            i += 1


def _flow_map(s, i):
    assert s[i] == "{"
    i += 1
    out = {}
    while True:
        i = _skip_ws(s, i)
        if i >= len(s):
            raise ValueError("unterminated flow mapping: " + repr(s))
        if s[i] == "}":
            return out, i + 1
        k, i = _flow_value(s, i, ":,}")
        i = _skip_ws(s, i)
        v = None
        if i < len(s) and s[i] == ":":
            v, i = _flow_value(s, i + 1, ",}")
        out[k] = v
        i = _skip_ws(s, i)
        if i < len(s) and s[i] == ",":
            i += 1


def _scalar(s):
    s = _strip_inline_comment(s).strip()
    if not s:
        return None
    if s[0] == "[":
        return _flow_seq(s, 0)[0]
    if s[0] == "{":
        return _flow_map(s, 0)[0]
    if s[0] in ("'", '"'):
        return _read_quoted(s, 0)[0]
    return _plain(s)


def _split_key(content):
    """Return (key, rest) when content is 'key: value' / 'key:', else None."""
    quote = None
    depth = 0
    i = 0
    if content[:1] in ("[", "{"):
        return None
    while i < len(content):
        c = content[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                if quote == "'" and i + 1 < len(content) and content[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if c in ("'", '"') and i == 0:
                quote = c
            elif c in "([{":
                depth += 1
            elif c in ")]}":
                depth -= 1
            elif c == ":" and depth == 0 and (i + 1 == len(content) or content[i + 1] in " \t"):
                key = content[:i].strip()
                if key[:1] in ("'", '"'):
                    key = _read_quoted(key, 0)[0]
                return key, content[i + 1:].strip()
            elif c == "#" and i > 0 and content[i - 1] in " \t":
                return None
        i += 1
    return None


class _Yaml:
    def __init__(self, text):
        self.lines = text.splitlines()
        self.i = 0

    @staticmethod
    def _indent(line):
        return len(line) - len(line.lstrip(" "))

    def _skip(self):
        while self.i < len(self.lines):
            st = self.lines[self.i].strip()
            if st == "" or st.startswith("#") or st in ("---", "..."):
                self.i += 1
                continue
            break

    def _is_item(self, content):
        return content == "-" or content.startswith("- ")

    def node(self, min_indent):
        self._skip()
        if self.i >= len(self.lines):
            return None
        line = self.lines[self.i]
        ind = self._indent(line)
        if ind < min_indent:
            return None
        content = line.strip()
        if self._is_item(content):
            return self.seq(ind)
        if _split_key(content) is not None:
            return self.mapping(ind)
        self.i += 1
        return _scalar(content)

    def seq(self, ind):
        out = []
        while True:
            self._skip()
            if self.i >= len(self.lines):
                break
            line = self.lines[self.i]
            if self._indent(line) != ind:
                break
            content = line.strip()
            if not self._is_item(content):
                break
            rest = content[1:].lstrip()
            if not rest:
                self.i += 1
                out.append(self.node(ind + 1))
                continue
            offset = len(content) - len(rest)
            self.lines[self.i] = " " * (ind + offset) + rest
            out.append(self.node(ind + 1))
        return out

    def _block_scalar(self, header, ind):
        style = header[0]
        chomp = "-" if "-" in header else ("+" if "+" in header else "")
        body = []
        block_ind = None
        while self.i < len(self.lines):
            line = self.lines[self.i]
            if line.strip() == "":
                body.append("")
                self.i += 1
                continue
            li = self._indent(line)
            if li <= ind:
                break
            if block_ind is None:
                block_ind = li
            if li < block_ind:
                break
            body.append(line[block_ind:])
            self.i += 1
        while body and body[-1] == "" and chomp != "+":
            body.pop()
        if style == "|":
            text = "\n".join(body)
        else:
            text = " ".join(b for b in body)
        if chomp != "-" and body:
            text += "\n"
        return text

    def mapping(self, ind):
        out = {}
        while True:
            self._skip()
            if self.i >= len(self.lines):
                break
            line = self.lines[self.i]
            if self._indent(line) != ind:
                break
            content = line.strip()
            if self._is_item(content):
                break
            kv = _split_key(content)
            if kv is None:
                break
            key, rest = kv
            self.i += 1
            rest_nc = _strip_inline_comment(rest).strip()
            if rest_nc == "":
                self._skip()
                value = None
                if self.i < len(self.lines):
                    nxt = self.lines[self.i]
                    ni = self._indent(nxt)
                    if ni > ind:
                        value = self.node(ind + 1)
                    elif ni == ind and self._is_item(nxt.strip()):
                        value = self.seq(ind)
                out[key] = value
            elif rest_nc[0] in ("|", ">") and rest_nc.strip("|>+-0123456789") == "":
                out[key] = self._block_scalar(rest_nc, ind)
            else:
                out[key] = _scalar(rest)
        return out


def parse_yaml(text):
    return _Yaml(text).node(0)


# ---------------------------------------------------------------------------
# catalog fixture
# ---------------------------------------------------------------------------

def _column(name, type_, nullable):
    return {"name": name, "type": type_, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None, "tags": [],
            "accepted_values": None, "meta": {}, "renamed_from": None}


def _fk(name, columns, ref_unique_id, referenced_columns, on_delete):
    return {"name": name, "columns": columns, "ref_unique_id": ref_unique_id,
            "referenced_columns": referenced_columns, "on_delete": on_delete,
            "on_update": "no_action", "cardinality": "many_to_one",
            "optional": False, "enforcement": "auto"}


def _node(unique_id, schema, name, columns, primary_key, foreign_keys):
    return {"unique_id": unique_id, "resource_type": "table", "package": None,
            "name": name, "database": None, "schema": schema, "source_name": None,
            "description": "", "subject_area": None, "tags": [], "owner": None,
            "meta": {}, "columns": columns, "primary_key": primary_key,
            "unique_keys": [], "foreign_keys": foreign_keys, "checks": [],
            "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": None}


def _build_catalog(mt):
    customer = _node(
        "table.core.customer", "core", "customer",
        [_column("id", "bigint", False), _column("name", "varchar(100)", True)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "table.core.orders", "core", "orders",
        [_column("id", "bigint", False),
         _column("customer_id", "bigint", False),
         _column("missing_id", "bigint", True)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [_fk("fk_o", ["customer_id"], "table.core.customer", ["id"], "cascade"),
         _fk("fk_m", ["missing_id"], "table.other.missing", ["id"], "no_action")],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": customer, "table.core.orders": orders},
    }
    return mt.manifest_from_dict(d)


def _norm_ref(value):
    return value.replace('"', "'").replace(" ", "") if isinstance(value, str) else value


# ---------------------------------------------------------------------------
# the test
# ---------------------------------------------------------------------------

def test_ac_rev_002_foreign_keys_written_with_ref_and_options():
    mt = _load_manifest_types()
    catalog = _build_catalog(mt)

    files = reverse_engineer.to_model_files(catalog)

    assert isinstance(files, dict)
    keys = {k.replace("\\", "/"): k for k in files}
    assert "core/orders.yml" in keys, sorted(files)
    text = files[keys["core/orders.yml"]]
    data = parse_yaml(text)
    assert isinstance(data, dict), text

    entities = data.get("entities") or []
    orders = [e for e in entities if isinstance(e, dict) and e.get("name") == "orders"]
    assert len(orders) == 1, text
    fks = orders[0].get("foreign_keys")
    assert isinstance(fks, list), text
    assert len(fks) == 2, text

    by_ref = {}
    for fk in fks:
        assert isinstance(fk, dict), text
        by_ref[_norm_ref(fk.get("references"))] = fk

    assert "ref('customer')" in by_ref, text
    fk_o = dict(by_ref["ref('customer')"])
    fk_o["references"] = _norm_ref(fk_o["references"])
    assert fk_o == {
        "name": "fk_o",
        "columns": ["customer_id"],
        "references": "ref('customer')",
        "referenced_columns": ["id"],
        "on_delete": "cascade",
    }, text

    assert "ref('missing')" in by_ref, text
    fk_missing = by_ref["ref('missing')"]
    assert fk_missing.get("columns") == ["missing_id"], text