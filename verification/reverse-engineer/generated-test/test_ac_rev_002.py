# hotdocs-criterion: sha256:21042aa2721f074d4fabe7bded8bdb3f5b6f9c35d2df6f2cdd9d97204bd76b32
import importlib.util
import re
import sys
from pathlib import Path

import reverse_engineer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars, literal/folded block scalars).
# ---------------------------------------------------------------------------

def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        c = text[i]
        if quote:
            if quote == "'" and c == "'" and i + 1 < len(text) and text[i + 1] == "'":
                i += 2
                continue
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        else:
            if c in "'\"" and (i == 0 or text[i - 1] in " [{,:"):
                quote = c
            elif c == "#" and (i == 0 or text[i - 1] in " \t"):
                return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", s):
        return int(s)
    if re.fullmatch(r"[-+]?([0-9]*\.[0-9]+|[0-9]+\.[0-9]*)([eE][-+]?[0-9]+)?", s):
        return float(s)
    return s


def _read_quoted(s, i):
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
            if c == "\\" and i + 1 < len(s):
                n = s[i + 1]
                out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}.get(n, n))
                i += 2
                continue
            if c == '"':
                return "".join(out), i + 1
            out.append(c)
            i += 1
    raise ValueError("unterminated quoted scalar: " + repr(s))


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t\n":
        i += 1
    return i


def _parse_flow(s, i):
    i = _skip_ws(s, i)
    c = s[i]
    if c == "[":
        items = []
        i = _skip_ws(s, i + 1)
        if s[i] == "]":
            return items, i + 1
        while True:
            v, i = _parse_flow(s, i)
            items.append(v)
            i = _skip_ws(s, i)
            if s[i] == ",":
                i = _skip_ws(s, i + 1)
                if s[i] == "]":
                    return items, i + 1
                continue
            if s[i] == "]":
                return items, i + 1
            raise ValueError("bad flow sequence: " + repr(s))
    if c == "{":
        d = {}
        i = _skip_ws(s, i + 1)
        if s[i] == "}":
            return d, i + 1
        while True:
            k, i = _parse_flow_scalar(s, i, key=True)
            i = _skip_ws(s, i)
            if s[i] == ":":
                v, i = _parse_flow(s, i + 1)
            else:
                v = None
            d[k] = v
            i = _skip_ws(s, i)
            if s[i] == ",":
                i = _skip_ws(s, i + 1)
                if s[i] == "}":
                    return d, i + 1
                continue
            if s[i] == "}":
                return d, i + 1
            raise ValueError("bad flow mapping: " + repr(s))
    return _parse_flow_scalar(s, i)


def _parse_flow_scalar(s, i, key=False):
    i = _skip_ws(s, i)
    if s[i] in "'\"":
        return _read_quoted(s, i)
    start = i
    depth = 0
    while i < len(s):
        c = s[i]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif depth <= 0 and c in ",]}":
            break
        elif depth <= 0 and key and c == ":" and (i + 1 >= len(s) or s[i + 1] in " \t"):
            break
        i += 1
    return _plain(s[start:i]), i


def _scalar(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{":
        v, _ = _parse_flow(t, 0)
        return v
    if t[0] in "'\"":
        v, _ = _read_quoted(t, 0)
        return v
    return _plain(t)


def _split_key(text):
    if text[:1] in "'\"":
        k, j = _read_quoted(text, 0)
        rest = text[j:]
        if rest.startswith(":"):
            return k, rest[1:].strip()
        return None
    m = re.match(r"^([^\s:#\[\]{},][^:]*?)\s*:(\s+(.*))?$", text)
    if not m:
        return None
    return m.group(1), (m.group(3) or "").strip()


def _is_seq(text):
    return text == "-" or text.startswith("- ")


def _balanced(t):
    depth = 0
    quote = None
    i = 0
    while i < len(t):
        c = t[i]
        if quote:
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        i += 1
    return depth <= 0


class _Reader:
    def __init__(self, text):
        self.raw = text.split("\n")
        self.lines = []
        for idx, line in enumerate(self.raw):
            if not line.strip():
                continue
            stripped = line.lstrip(" ")
            if stripped.startswith("#") or stripped.strip() in ("---", "..."):
                continue
            self.lines.append([len(line) - len(stripped), _strip_comment(stripped), idx])

    def parse(self):
        if not self.lines:
            return None
        v, _ = self.block(0, self.lines[0][0])
        return v

    def block(self, idx, indent):
        if _is_seq(self.lines[idx][1]):
            return self.seq(idx, indent)
        return self.mapping(idx, indent)

    def value_after(self, idx, indent, rest):
        # idx is the index of the line holding the key/dash
        if rest == "":
            if idx + 1 < len(self.lines):
                ni, nt, _ = self.lines[idx + 1]
                if ni > indent or (ni == indent and _is_seq(nt)):
                    return self.block(idx + 1, ni)
            return None, idx + 1
        if rest[0] in "|>":
            return self.block_scalar(idx, indent, rest)
        if rest[0] in "[{" and not _balanced(rest):
            buf = rest
            j = idx + 1
            while j < len(self.lines) and not _balanced(buf):
                buf += " " + self.lines[j][1]
                j += 1
            return _scalar(buf), j
        return _scalar(rest), idx + 1

    def block_scalar(self, idx, indent, header):
        raw_idx = self.lines[idx][2]
        body = []
        r = raw_idx + 1
        block_indent = None
        while r < len(self.raw):
            line = self.raw[r]
            if line.strip() == "":
                body.append("")
                r += 1
                continue
            ind = len(line) - len(line.lstrip(" "))
            if ind <= indent:
                break
            if block_indent is None:
                block_indent = ind
            body.append(line[block_indent:])
            r += 1
        while body and body[-1] == "":
            body.pop()
        if header.startswith("|"):
            text = "\n".join(body)
        else:
            text = " ".join(b for b in body)
        if "-" not in header:
            text += "\n"
        j = idx + 1
        while j < len(self.lines) and self.lines[j][2] < r:
            j += 1
        return text, j

    def seq(self, idx, indent):
        out = []
        while idx < len(self.lines):
            ind, text, _ = self.lines[idx]
            if ind != indent or not _is_seq(text):
                break
            rest = text[1:].lstrip(" ")
            if rest == "":
                v, idx = self.value_after(idx, indent, "")
                out.append(v)
                continue
            sk = _split_key(rest) if rest[0] not in "[{" else None
            if sk is not None:
                new_indent = indent + (len(text) - len(rest))
                self.lines[idx] = [new_indent, rest, self.lines[idx][2]]
                v, idx = self.mapping(idx, new_indent)
                out.append(v)
                continue
            v, idx = self.value_after(idx, indent, rest)
            out.append(v)
        return out, idx

    def mapping(self, idx, indent):
        out = {}
        while idx < len(self.lines):
            ind, text, _ = self.lines[idx]
            if ind != indent or _is_seq(text):
                break
            sk = _split_key(text)
            if sk is None:
                raise ValueError("cannot parse YAML line: " + repr(text))
            k, rest = sk
            v, idx = self.value_after(idx, indent, rest)
            out[k] = v
        return out, idx


def parse_yaml(text):
    return _Reader(text).parse()


# ---------------------------------------------------------------------------


def _node(unique_id, name, schema, columns, primary_key, foreign_keys):
    return {
        "unique_id": unique_id,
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
        "primary_key": primary_key,
        "unique_keys": [],
        "foreign_keys": foreign_keys,
        "checks": [],
        "indexes": [],
        "physical": {},
        "grants": [],
        "renamed_from": None,
        "original_file_path": None,
    }


def _column(name, nullable):
    return {
        "name": name,
        "type": "bigint",
        "nullable": nullable,
        "default": None,
        "identity": False,
        "description": "",
        "classification": None,
        "tags": [],
        "accepted_values": None,
        "meta": {},
        "renamed_from": None,
    }


def _fk(name, columns, ref_unique_id, referenced_columns, on_delete):
    return {
        "name": name,
        "columns": columns,
        "ref_unique_id": ref_unique_id,
        "referenced_columns": referenced_columns,
        "on_delete": on_delete,
        "on_update": "no_action",
        "cardinality": "many_to_one",
        "optional": False,
        "enforcement": "auto",
    }


def _catalog(mt):
    customer = _node(
        "table.core.customer",
        "customer",
        "core",
        [_column("id", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "table.core.orders",
        "orders",
        "core",
        [_column("id", False), _column("customer_id", False), _column("missing_id", False)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            _fk("fk_o", ["customer_id"], "table.core.customer", ["id"], "cascade"),
            _fk("fk_m", ["missing_id"], "table.other.missing", ["id"], "no_action"),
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


def test_ac_rev_002_foreign_keys_written_with_ref_and_actions():
    mt = _load_manifest_types()
    catalog = _catalog(mt)

    files = reverse_engineer.to_model_files(catalog)
    assert isinstance(files, dict)

    norm = {str(k).replace("\\", "/"): v for k, v in files.items()}
    assert "core/orders.yml" in norm, sorted(norm)
    # The missing target adds nothing else: no file is produced for it.
    assert not any("missing" in k for k in norm), sorted(norm)

    doc = parse_yaml(norm["core/orders.yml"])
    assert isinstance(doc, dict), doc
    entities = doc.get("entities") or []
    orders = [e for e in entities if isinstance(e, dict) and e.get("name") == "orders"]
    assert len(orders) == 1, entities
    fks = orders[0].get("foreign_keys")
    assert isinstance(fks, list), orders[0]
    assert len(fks) == 2, fks

    expected = {
        "name": "fk_o",
        "columns": ["customer_id"],
        "references": "ref('customer')",
        "referenced_columns": ["id"],
        "on_delete": "cascade",
    }
    to_customer = [fk for fk in fks if fk.get("references") == "ref('customer')"]
    assert to_customer == [expected], fks

    to_missing = [fk for fk in fks if fk.get("references") == "ref('missing')"]
    assert len(to_missing) == 1, fks
    assert to_missing[0].get("columns") == ["missing_id"], to_missing[0]