# hotdocs-criterion: sha256:80e3ecca680bf097f972496c9bda3d0a0cbea3e186abab31960d210e4297452e
"""AC-REV-002: foreign keys are written with ref('<target name>'), cascade
actions and an optional trailing enforcement key; a foreign key to a table
missing from the catalog still names the target's table."""

import importlib.util
import re
import sys
from pathlib import Path

import reverse_engineer


# ---------------------------------------------------------------- loading

def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "manifest_types")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ------------------------------------------------------- minimal YAML reader

def _strip_comment(s):
    q = None
    for i, c in enumerate(s):
        if q:
            if c == q:
                q = None
        elif c in "'\"":
            q = c
        elif c == "#" and (i == 0 or s[i - 1] in " \t"):
            return s[:i].rstrip()
    return s


def _convert_plain(s):
    s = s.strip()
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", s):
        return int(s)
    if re.fullmatch(r"[-+]?([0-9]+\.[0-9]*|\.[0-9]+)([eE][-+]?[0-9]+)?", s):
        return float(s)
    return s


def _skip_ws(s, i):
    while i < len(s) and s[i] in " \t":
        i += 1
    return i


def _parse_quoted(s, i):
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
    return "".join(out), i


def _parse_plain_flow(s, i, key_mode):
    start = i
    while i < len(s):
        c = s[i]
        if c in ",]}":
            break
        if key_mode and c == ":" and (i + 1 == len(s) or s[i + 1] in " ,]}"):
            break
        i += 1
    return _convert_plain(s[start:i]), i


def _parse_flow(s, i, key_mode=False):
    i = _skip_ws(s, i)
    c = s[i] if i < len(s) else ""
    if c == "[":
        i += 1
        items = []
        while True:
            i = _skip_ws(s, i)
            if i >= len(s) or s[i] == "]":
                return items, i + 1
            v, i = _parse_flow(s, i)
            items.append(v)
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == ",":
                i += 1
    if c == "{":
        i += 1
        d = {}
        while True:
            i = _skip_ws(s, i)
            if i >= len(s) or s[i] == "}":
                return d, i + 1
            k, i = _parse_flow(s, i, key_mode=True)
            i = _skip_ws(s, i)
            v = None
            if i < len(s) and s[i] == ":":
                i += 1
                i = _skip_ws(s, i)
                if i < len(s) and s[i] not in ",}":
                    v, i = _parse_flow(s, i)
            d[k] = v
            i = _skip_ws(s, i)
            if i < len(s) and s[i] == ",":
                i += 1
    if c in "'\"" and c:
        return _parse_quoted(s, i)
    return _parse_plain_flow(s, i, key_mode)


def _parse_scalar_text(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{":
        v, _ = _parse_flow(t, 0)
        return v
    if t[0] in "'\"":
        v, _ = _parse_quoted(t, 0)
        return v
    return _convert_plain(t)


def _flow_depth(text):
    depth = 0
    q = None
    for c in text:
        if q:
            if c == q:
                q = None
        elif c in "'\"":
            q = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
    return depth


def _split_key(text):
    q = None
    depth = 0
    for i, c in enumerate(text):
        if q:
            if c == q:
                q = None
        elif c in "'\"":
            q = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        elif c == ":" and depth == 0 and (i + 1 == len(text) or text[i + 1] in " \t"):
            return text[:i].strip(), text[i + 1:].strip()
    return None


def _is_seq_item(text):
    return text == "-" or text.startswith("- ")


def _read_value(lines, i, indent, value):
    """value is the text after 'key:' on line i-1; i points to the next line."""
    n = len(lines)
    if value in ("|", ">", "|-", ">-", "|+", ">+"):
        parts = []
        while i < n and lines[i][0] > indent:
            parts.append(lines[i][1])
            i += 1
        sep = "\n" if value.startswith("|") else " "
        return sep.join(parts), i
    if value and value[0] in "[{":
        while _flow_depth(value) > 0 and i < n:
            value = value + " " + lines[i][1]
            i += 1
        return _parse_scalar_text(value), i
    if value:
        return _parse_scalar_text(value), i
    if i < n and (lines[i][0] > indent or (lines[i][0] == indent and _is_seq_item(lines[i][1]))):
        return _parse_block(lines, i, lines[i][0])
    return None, i


def _parse_block(lines, i, indent):
    n = len(lines)
    text = lines[i][1]
    if _is_seq_item(text):
        items = []
        while i < n and lines[i][0] == indent and _is_seq_item(lines[i][1]):
            t = lines[i][1]
            rest = t[1:].lstrip()
            if not rest:
                i += 1
                if i < n and lines[i][0] > indent:
                    v, i = _parse_block(lines, i, lines[i][0])
                else:
                    v = None
                items.append(v)
                continue
            off = len(t) - len(rest)
            lines[i] = [indent + off, rest]
            v, i = _parse_block(lines, i, indent + off)
            items.append(v)
        return items, i
    if _split_key(text) is None:
        value = text
        i += 1
        if value and value[0] in "[{":
            while _flow_depth(value) > 0 and i < n:
                value = value + " " + lines[i][1]
                i += 1
        return _parse_scalar_text(value), i
    d = {}
    while i < n and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        kv = _split_key(lines[i][1])
        if kv is None:
            break
        k, v = kv
        key = _parse_scalar_text(k) if k[:1] in "'\"" else k
        val, i = _read_value(lines, i + 1, indent, v)
        d[key] = val
    return d, i


def parse_yaml(text):
    lines = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        lines.append([indent, _strip_comment(raw.strip())])
    if not lines:
        return None
    value, _ = _parse_block(lines, 0, lines[0][0])
    return value


# ---------------------------------------------------------------- catalog

def _col(name, typ, nullable):
    return {"name": name, "type": typ, "nullable": nullable, "default": None,
            "identity": False, "description": "", "classification": None,
            "tags": [], "accepted_values": None, "meta": {}, "renamed_from": None}


def _node(name, schema, columns, primary_key, foreign_keys):
    return {"unique_id": "table." + schema + "." + name, "resource_type": "table",
            "package": None, "name": name, "database": None, "schema": schema,
            "source_name": None, "description": "", "subject_area": None, "tags": [],
            "owner": None, "meta": {}, "columns": columns, "primary_key": primary_key,
            "unique_keys": [], "foreign_keys": foreign_keys, "checks": [],
            "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
            "original_file_path": None}


def _fk(name, columns, ref, referenced, on_delete):
    return {"name": name, "columns": columns, "ref_unique_id": ref,
            "referenced_columns": referenced, "on_delete": on_delete,
            "on_update": "no_action", "cardinality": "many_to_one",
            "optional": False, "enforcement": "auto"}


def _catalog():
    mt = _manifest_types()
    customer = _node(
        "customer", "core",
        [_col("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "orders", "core",
        [_col("id", "bigint", False), _col("customer_id", "bigint", False),
         _col("missing_id", "bigint", False)],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            _fk("fk_o", ["customer_id"], "table.core.customer", ["id"], "cascade"),
            _fk("fk_orders_missing", ["missing_id"], "table.other.missing", ["id"], "no_action"),
        ],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None,
        "target_name": "dev",
        "adapter_type": "postgres",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {"table.core.customer": customer, "table.core.orders": orders},
    }
    return mt.manifest_from_dict(d)


def _orders_fks(files):
    by_path = {str(k).replace("\\", "/"): v for k, v in files.items()}
    assert "core/orders.yml" in by_path, sorted(by_path)
    data = parse_yaml(by_path["core/orders.yml"])
    entities = [e for e in data["entities"] if e.get("name") == "orders"]
    assert len(entities) == 1, data
    return entities[0].get("foreign_keys")


EXPECTED_FK_O = {"name": "fk_o", "columns": ["customer_id"],
                 "references": "ref('customer')", "referenced_columns": ["id"],
                 "on_delete": "cascade"}


def _split(fks):
    assert isinstance(fks, list) and len(fks) == 2, fks
    fk_o = [fk for fk in fks if fk.get("name") == "fk_o"]
    missing = [fk for fk in fks if fk.get("references") == "ref('missing')"]
    assert len(fk_o) == 1, fks
    assert len(missing) == 1, fks
    return fk_o[0], missing[0]


def test_foreign_keys_without_enforcement():
    files = reverse_engineer.to_model_files(_catalog())
    fks = _orders_fks(files)
    fk_o, missing = _split(fks)
    assert fks[0] == EXPECTED_FK_O
    assert fk_o == EXPECTED_FK_O
    assert missing["references"] == "ref('missing')"
    assert missing["columns"] == ["missing_id"]
    assert missing["referenced_columns"] == ["id"]
    assert "on_delete" not in missing and "on_update" not in missing
    for fk in fks:
        assert "enforcement" not in fk, fk


def test_foreign_keys_with_native_enforcement():
    files = reverse_engineer.to_model_files(_catalog(), foreign_key_enforcement="native")
    fks = _orders_fks(files)
    fk_o, missing = _split(fks)
    expected = dict(EXPECTED_FK_O)
    expected["enforcement"] = "native"
    assert fk_o == expected
    assert missing["references"] == "ref('missing')"
    assert missing["columns"] == ["missing_id"]
    for fk in (fk_o, missing):
        assert fk.get("enforcement") == "native", fk
        assert list(fk.keys())[-1] == "enforcement", list(fk.keys())