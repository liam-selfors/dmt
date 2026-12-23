# hotdocs-criterion: sha256:94425ff3e1382f311c565889f9c6fc16429458821708cfda7da2bfff349ef5fd
import importlib.util
import json
import re
import sys
from pathlib import Path

import reverse_engineer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _load_manifest_types():
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    candidates = []
    for slug in ("manifest-types", "comp-manifest-types"):
        base = gen / slug
        candidates.append(base / "manifest_types.py")
        candidates.append(base / "manifest_types" / "__init__.py")
        mod_name = slug.replace("-", "_")
        candidates.append(base / (mod_name + ".py"))
        candidates.append(base / mod_name / "__init__.py")
    for path in candidates:
        if path.is_file():
            existing = sys.modules.get("manifest_types")
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        return existing
                except OSError:
                    pass
            return load_module(str(path), "manifest_types")
    raise AssertionError("manifest-types dependency not found under " + str(gen))


# ---------------------------------------------------------------------------
# Minimal YAML reader for the block/flow subset a YAML dumper emits.
# ---------------------------------------------------------------------------

def _lines(text):
    out = []
    for raw in text.splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or s in ("---", "..."):
            continue
        ind = len(raw) - len(raw.lstrip(" "))
        out.append([ind, raw.rstrip().lstrip(" ")])
    return out


def _is_seq(c):
    return c == "-" or c.startswith("- ")


def _split_key(c):
    quote = None
    depth = 0
    k = 0
    while k < len(c):
        ch = c[k]
        if quote:
            if ch == quote:
                if quote == "'" and k + 1 < len(c) and c[k + 1] == "'":
                    k += 2
                    continue
                quote = None
            elif ch == "\\" and quote == '"':
                k += 2
                continue
        else:
            if ch in ("'", '"'):
                quote = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            elif ch == ":" and depth == 0 and (k + 1 == len(c) or c[k + 1] == " "):
                return c[:k].strip(), c[k + 1:].strip()
        k += 1
    return None


def _split_top(s):
    parts = []
    quote = None
    depth = 0
    cur = ""
    k = 0
    while k < len(s):
        ch = s[k]
        if quote:
            cur += ch
            if ch == quote:
                if quote == "'" and k + 1 < len(s) and s[k + 1] == "'":
                    cur += "'"
                    k += 2
                    continue
                quote = None
            elif ch == "\\" and quote == '"' and k + 1 < len(s):
                cur += s[k + 1]
                k += 2
                continue
        else:
            if ch in ("'", '"'):
                quote = ch
                cur += ch
            elif ch in "[{":
                depth += 1
                cur += ch
            elif ch in "]}":
                depth -= 1
                cur += ch
            elif ch == "," and depth == 0:
                parts.append(cur.strip())
                cur = ""
            else:
                cur += ch
        k += 1
    if cur.strip():
        parts.append(cur.strip())
    return parts


def _scalar(s):
    s = s.strip()
    if s.startswith("!!"):
        sp = s.find(" ")
        s = s[sp + 1:].strip() if sp != -1 else ""
    if s.startswith("[") and s.endswith("]"):
        return [_scalar(p) for p in _split_top(s[1:-1])]
    if s.startswith("{") and s.endswith("}"):
        out = {}
        for p in _split_top(s[1:-1]):
            kv = _split_key(p)
            if kv is None:
                out[_scalar(p)] = None
            else:
                out[_scalar(kv[0])] = _scalar(kv[1])
        return out
    if len(s) >= 2 and s[0] == "'" and s[-1] == "'":
        return s[1:-1].replace("''", "'")
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        try:
            return json.loads(s)
        except ValueError:
            return s[1:-1]
    if s in ("", "~", "null", "Null", "NULL"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if re.fullmatch(r"[-+]?[0-9]+", s):
        return int(s)
    return s


def _block(lines, i, ind):
    c = lines[i][1]
    if _is_seq(c):
        return _seq(lines, i, ind)
    if _split_key(c) is not None:
        return _map(lines, i, ind)
    return _scalar(c), i + 1


def _seq(lines, i, ind):
    out = []
    while i < len(lines) and lines[i][0] == ind and _is_seq(lines[i][1]):
        c = lines[i][1]
        rest = c[1:].lstrip(" ")
        if rest == "":
            if i + 1 < len(lines) and lines[i + 1][0] > ind:
                val, i = _block(lines, i + 1, lines[i + 1][0])
            else:
                val, i = None, i + 1
        else:
            newind = ind + (len(c) - len(rest))
            lines[i] = [newind, rest]
            val, i = _block(lines, i, newind)
        out.append(val)
    return out, i


def _map(lines, i, ind):
    out = {}
    while i < len(lines) and lines[i][0] == ind and not _is_seq(lines[i][1]):
        kv = _split_key(lines[i][1])
        if kv is None:
            break
        key, rest = _scalar(kv[0]), kv[1]
        if rest == "":
            if i + 1 < len(lines) and (
                lines[i + 1][0] > ind
                or (lines[i + 1][0] == ind and _is_seq(lines[i + 1][1]))
            ):
                val, i = _block(lines, i + 1, lines[i + 1][0])
            else:
                val, i = None, i + 1
        elif rest[0] in "|>":
            parts = []
            i += 1
            while i < len(lines) and lines[i][0] > ind:
                parts.append(lines[i][1])
                i += 1
            val = "\n".join(parts)
        else:
            val, i = _scalar(rest), i + 1
        out[key] = val
    return out, i


def parse_yaml(text):
    lines = _lines(text)
    if not lines:
        return None
    val, _ = _block(lines, 0, lines[0][0])
    return val


# ---------------------------------------------------------------------------
# Catalog fixture
# ---------------------------------------------------------------------------

def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(unique_id, schema, name, columns, primary_key, foreign_keys):
    return {
        "unique_id": unique_id, "resource_type": "table", "package": None,
        "name": name, "database": None, "schema": schema, "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None, "meta": {},
        "columns": columns, "primary_key": primary_key, "unique_keys": [],
        "foreign_keys": foreign_keys, "checks": [], "indexes": [], "physical": {},
        "grants": [], "renamed_from": None, "original_file_path": None,
    }


def _build_catalog():
    mt = _load_manifest_types()
    customer = _node(
        "table.core.customer", "core", "customer",
        [_column("id", "bigint", False)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "table.core.orders", "core", "orders",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("other_id", "bigint", True),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            {"name": "fk_o", "columns": ["customer_id"],
             "ref_unique_id": "table.core.customer", "referenced_columns": ["id"],
             "on_delete": "cascade", "on_update": "no_action",
             "cardinality": "many_to_one", "optional": False, "enforcement": "auto"},
            {"name": "fk_missing", "columns": ["other_id"],
             "ref_unique_id": "table.other.missing", "referenced_columns": ["id"],
             "on_delete": "no_action", "on_update": "no_action",
             "cardinality": "many_to_one", "optional": True, "enforcement": "auto"},
        ],
    )
    d = {
        "metadata": mt.new_metadata(),
        "project_name": None, "target_name": "dev", "adapter_type": "duckdb",
        "defaults": {"enforcement": "auto", "strict_constraints": False},
        "nodes": {
            "table.core.customer": customer,
            "table.core.orders": orders,
        },
    }
    return mt.manifest_from_dict(d)


def _orders_foreign_keys(files):
    assert isinstance(files, dict)
    found = None
    for path, text in files.items():
        doc = parse_yaml(text)
        if not isinstance(doc, dict):
            continue
        for ent in doc.get("entities") or []:
            if isinstance(ent, dict) and ent.get("name") == "orders":
                assert found is None, "orders entity written more than once"
                found = ent
    assert found is not None, "no orders entity in " + repr(sorted(files))
    fks = found.get("foreign_keys")
    assert isinstance(fks, list), repr(found)
    return fks


EXPECTED_FK_O = {
    "name": "fk_o",
    "columns": ["customer_id"],
    "references": "ref('customer')",
    "referenced_columns": ["id"],
    "on_delete": "cascade",
}


def _split_fks(fks):
    assert len(fks) == 2, repr(fks)
    fk_o = [fk for fk in fks if fk.get("references") == "ref('customer')"]
    missing = [fk for fk in fks if fk.get("references") == "ref('missing')"]
    assert len(fk_o) == 1, repr(fks)
    assert len(missing) == 1, repr(fks)
    return fk_o[0], missing[0]


def test_ac_rev_002_foreign_keys_without_enforcement():
    catalog = _build_catalog()
    files = reverse_engineer.to_model_files(catalog)
    fks = _orders_foreign_keys(files)
    fk_o, missing = _split_fks(fks)

    assert fk_o == EXPECTED_FK_O
    assert missing["references"] == "ref('missing')"
    assert missing["columns"] == ["other_id"]
    assert "enforcement" not in fk_o
    assert "enforcement" not in missing


def test_ac_rev_002_foreign_keys_with_native_enforcement():
    catalog = _build_catalog()
    files = reverse_engineer.to_model_files(catalog, foreign_key_enforcement="native")
    fks = _orders_foreign_keys(files)
    fk_o, missing = _split_fks(fks)

    expected = dict(EXPECTED_FK_O)
    expected["enforcement"] = "native"
    assert fk_o == expected
    assert list(fk_o.keys())[-1] == "enforcement"

    assert missing["references"] == "ref('missing')"
    assert missing["columns"] == ["other_id"]
    assert missing.get("enforcement") == "native"
    assert list(missing.keys())[-1] == "enforcement"