# hotdocs-criterion: sha256:6e1d0b5c8ec547856e889d32374cf384fabcaa5917fe1b99a58326e44cb4992c
import importlib.util
import json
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
# Minimal YAML subset parser (no third-party packages allowed)
# ---------------------------------------------------------------------------

def _scan(text):
    """Yield (index, char, in_quote, depth) for each char."""
    in_s = False
    in_d = False
    depth = 0
    i = 0
    while i < len(text):
        ch = text[i]
        if in_d:
            if ch == "\\":
                yield i, ch, True, depth
                i += 1
                if i < len(text):
                    yield i, text[i], True, depth
                i += 1
                continue
            if ch == '"':
                in_d = False
            yield i, ch, True, depth
        elif in_s:
            if ch == "'":
                in_s = False
            yield i, ch, True, depth
        else:
            if ch == '"':
                in_d = True
                yield i, ch, True, depth
            elif ch == "'":
                in_s = True
                yield i, ch, True, depth
            else:
                if ch in "[{":
                    depth += 1
                elif ch in "]}":
                    depth -= 1
                yield i, ch, False, depth
        i += 1


def _strip_comment(line):
    for i, ch, q, _d in _scan(line):
        if ch == "#" and not q and (i == 0 or line[i - 1] in " \t"):
            return line[:i].rstrip()
    return line.rstrip()


def _depth(text):
    d = 0
    for _i, _ch, _q, dep in _scan(text):
        d = dep
    return d


def _split_key(text):
    if text.startswith("[") or text.startswith("{"):
        return None
    for i, ch, q, dep in _scan(text):
        if ch == ":" and not q and dep == 0:
            if i + 1 == len(text):
                return _parse_scalar(text[:i]), ""
            if text[i + 1] in " \t":
                return _parse_scalar(text[:i]), text[i + 1:].strip()
    return None


def _resolve_plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    try:
        return int(s)
    except ValueError:
        pass
    try:
        if any(c.isdigit() for c in s):
            return float(s)
    except ValueError:
        pass
    return s


class _Flow:
    def __init__(self, s):
        self.s = s
        self.p = 0

    def ws(self):
        while self.p < len(self.s) and self.s[self.p] in " \t":
            self.p += 1

    def value(self, in_map_key=False):
        self.ws()
        c = self.s[self.p] if self.p < len(self.s) else ""
        if c == "[":
            return self.seq()
        if c == "{":
            return self.mapping()
        if c == "'":
            return self.single()
        if c == '"':
            return self.double()
        return self.plain(in_map_key)

    def seq(self):
        self.p += 1
        out = []
        while True:
            self.ws()
            if self.s[self.p] == "]":
                self.p += 1
                return out
            out.append(self.value())
            self.ws()
            if self.s[self.p] == ",":
                self.p += 1

    def mapping(self):
        self.p += 1
        out = {}
        while True:
            self.ws()
            if self.s[self.p] == "}":
                self.p += 1
                return out
            k = self.value(in_map_key=True)
            self.ws()
            v = None
            if self.p < len(self.s) and self.s[self.p] == ":":
                self.p += 1
                v = self.value()
            out[k] = v
            self.ws()
            if self.s[self.p] == ",":
                self.p += 1

    def single(self):
        self.p += 1
        buf = []
        while True:
            ch = self.s[self.p]
            if ch == "'":
                if self.p + 1 < len(self.s) and self.s[self.p + 1] == "'":
                    buf.append("'")
                    self.p += 2
                    continue
                self.p += 1
                return "".join(buf)
            buf.append(ch)
            self.p += 1

    def double(self):
        start = self.p
        self.p += 1
        while True:
            ch = self.s[self.p]
            if ch == "\\":
                self.p += 2
                continue
            if ch == '"':
                self.p += 1
                return json.loads(self.s[start:self.p])
            self.p += 1

    def plain(self, in_map_key):
        start = self.p
        while self.p < len(self.s):
            ch = self.s[self.p]
            if ch in ",]}":
                break
            if in_map_key and ch == ":" and (
                self.p + 1 >= len(self.s) or self.s[self.p + 1] in " \t,]}"
            ):
                break
            self.p += 1
        return _resolve_plain(self.s[start:self.p])


def _parse_scalar(s):
    s = s.strip()
    if not s:
        return None
    if s[0] in "[{'\"":
        return _Flow(s).value()
    return _resolve_plain(s)


def parse_yaml(text):
    raw = []
    for line in text.splitlines():
        stripped = _strip_comment(line)
        if not stripped.strip():
            continue
        if stripped.strip() in ("---", "..."):
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        raw.append([indent, stripped.strip()])
    # join multi-line flow collections
    lines = []
    i = 0
    while i < len(raw):
        ind, txt = raw[i]
        while _depth(txt) > 0 and i + 1 < len(raw):
            i += 1
            txt = txt + " " + raw[i][1]
        lines.append([ind, txt])
        i += 1
    if not lines:
        return None
    val, _ = _parse_node(lines, 0, lines[0][0])
    return val


def _is_seq_item(txt):
    return txt == "-" or txt.startswith("- ")


def _parse_node(lines, i, ind):
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, ind)
    if _split_key(lines[i][1]) is not None:
        return _parse_map(lines, i, ind)
    return _parse_scalar(lines[i][1]), i + 1


def _parse_seq(lines, i, ind):
    out = []
    while i < len(lines) and lines[i][0] == ind and _is_seq_item(lines[i][1]):
        txt = lines[i][1]
        rest = txt[1:].lstrip()
        if rest == "":
            if i + 1 < len(lines) and lines[i + 1][0] > ind:
                item, i = _parse_node(lines, i + 1, lines[i + 1][0])
            else:
                item, i = None, i + 1
        elif _is_seq_item(rest) or _split_key(rest) is not None:
            new_ind = ind + (len(txt) - len(rest))
            lines[i] = [new_ind, rest]
            item, i = _parse_node(lines, i, new_ind)
        else:
            item, i = _parse_scalar(rest), i + 1
        out.append(item)
    return out, i


def _parse_map(lines, i, ind):
    out = {}
    while i < len(lines) and lines[i][0] == ind and not _is_seq_item(lines[i][1]):
        kv = _split_key(lines[i][1])
        if kv is None:
            break
        key, rest = kv
        if rest == "":
            if i + 1 < len(lines) and (
                lines[i + 1][0] > ind
                or (lines[i + 1][0] == ind and _is_seq_item(lines[i + 1][1]))
            ):
                val, i = _parse_node(lines, i + 1, lines[i + 1][0])
            else:
                val, i = None, i + 1
        elif rest[0] in "|>":
            parts = []
            i += 1
            while i < len(lines) and lines[i][0] > ind:
                parts.append(lines[i][1])
                i += 1
            sep = "\n" if rest[0] == "|" else " "
            val = sep.join(parts)
        else:
            val, i = _parse_scalar(rest), i + 1
        out[key] = val
    return out, i


# ---------------------------------------------------------------------------
# Catalog fixture
# ---------------------------------------------------------------------------

def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _fk(name, columns, ref_unique_id, referenced_columns, on_delete):
    return {
        "name": name, "columns": columns, "ref_unique_id": ref_unique_id,
        "referenced_columns": referenced_columns, "on_delete": on_delete,
        "on_update": "no_action", "cardinality": "many_to_one",
        "optional": False, "enforcement": "auto",
    }


def _node(name, schema, columns, primary_key, foreign_keys):
    return {
        "unique_id": "table." + schema + "." + name, "resource_type": "table",
        "package": None, "name": name, "database": None, "schema": schema,
        "source_name": None, "description": "", "subject_area": None, "tags": [],
        "owner": None, "meta": {}, "columns": columns, "primary_key": primary_key,
        "unique_keys": [], "foreign_keys": foreign_keys, "checks": [], "indexes": [],
        "physical": {}, "grants": [], "renamed_from": None, "original_file_path": None,
    }


def _build_catalog():
    mt = _load_manifest_types()
    customer = _node(
        "customer", "core",
        [_column("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "orders", "core",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("other_id", "bigint", False),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            _fk("fk_o", ["customer_id"], "table.core.customer", ["id"], "cascade"),
            _fk("fk_m", ["other_id"], "table.other.missing", ["id"], "no_action"),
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


def test_ac_rev_002_foreign_keys_written_with_ref_and_missing_target():
    catalog = _build_catalog()
    files = reverse_engineer.to_model_files(catalog)

    norm = {str(k).replace("\\", "/"): v for k, v in files.items()}
    assert "core/orders.yml" in norm, sorted(norm)
    # A missing target adds nothing else: no file for it.
    assert not any("missing" in p for p in norm), sorted(norm)

    doc = parse_yaml(norm["core/orders.yml"])
    assert isinstance(doc, dict), norm["core/orders.yml"]
    entities = doc.get("entities") or []
    orders = [e for e in entities if isinstance(e, dict) and e.get("name") == "orders"]
    assert len(orders) == 1, norm["core/orders.yml"]

    fks = orders[0].get("foreign_keys")
    assert isinstance(fks, list), norm["core/orders.yml"]
    assert len(fks) == 2, fks

    fk_o = [fk for fk in fks if fk.get("name") == "fk_o"]
    assert len(fk_o) == 1, fks
    assert fk_o[0] == {
        "name": "fk_o",
        "columns": ["customer_id"],
        "references": "ref('customer')",
        "referenced_columns": ["id"],
        "on_delete": "cascade",
    }

    missing = [fk for fk in fks if fk.get("references") == "ref('missing')"]
    assert len(missing) == 1, fks
    assert missing[0].get("columns") == ["other_id"], missing[0]