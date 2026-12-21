# hotdocs-criterion: sha256:265f13d5bb95ab41ae6537c04431b1c01c6933aad1aeef04edfab6a6342d9ce4
"""AC-REV-002: foreign keys are reverse engineered as ref() expressions.

Given a catalog with core.customer and core.orders whose foreign key
fk_o [customer_id] -> table.core.customer [id] has on_delete cascade, and a
foreign key to table.other.missing, when to_model_files is called, then the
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
    base = _gen_dir() / "manifest-types"
    flat = base / "manifest_types.py"
    path = flat if flat.is_file() else base / "manifest_types" / "__init__.py"
    existing = sys.modules.get("manifest_types")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "manifest_types")


# ---------------------------------------------------------------------------
# Minimal YAML reader (block mappings/sequences, simple flow collections,
# plain and quoted scalars), enough for generated model files.
# ---------------------------------------------------------------------------


def _strip_comment(text):
    quote = None
    for idx, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
        elif ch in ("'", '"') and (idx == 0 or text[idx - 1] in " [{,:"):
            quote = ch
        elif ch == "#" and (idx == 0 or text[idx - 1] in " \t"):
            return text[:idx].rstrip()
    return text.rstrip()


def _prepare_lines(text):
    lines = []
    for raw in text.splitlines():
        if raw.strip() in ("---", "...") and not raw.startswith(" "):
            continue
        stripped = _strip_comment(raw)
        if not stripped.strip():
            continue
        indent = len(stripped) - len(stripped.lstrip(" "))
        lines.append([indent, stripped.strip()])
    return lines


def _split_flow(inner):
    parts = []
    depth = 0
    quote = None
    current = ""
    for ch in inner:
        if quote:
            current += ch
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"') and not current.strip():
            quote = ch
            current += ch
            continue
        if ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        if ch == "," and depth == 0:
            parts.append(current.strip())
            current = ""
        else:
            current += ch
    if current.strip():
        parts.append(current.strip())
    return parts


def _find_key_sep(text):
    """Index of the ': ' (or trailing ':') separating a mapping key, or -1."""
    if not text or text[0] in "[{":
        return -1
    quote = None
    start = 0
    if text[0] in ("'", '"'):
        quote = text[0]
        end = text.find(quote, 1)
        while quote == "'" and end != -1 and end + 1 < len(text) and text[end + 1] == "'":
            end = text.find(quote, end + 2)
        if end == -1:
            return -1
        start = end + 1
    for idx in range(start, len(text)):
        if text[idx] == ":" and (idx + 1 == len(text) or text[idx + 1] == " "):
            return idx
    return -1


def _scalar(text):
    text = text.strip()
    if text == "":
        return None
    if text.startswith("[") and text.endswith("]"):
        return [_scalar(p) for p in _split_flow(text[1:-1])]
    if text.startswith("{") and text.endswith("}"):
        result = {}
        for part in _split_flow(text[1:-1]):
            sep = _find_key_sep(part)
            result[_scalar(part[:sep])] = _scalar(part[sep + 1:])
        return result
    if len(text) >= 2 and text[0] == '"' and text[-1] == '"':
        return json.loads(text)
    if len(text) >= 2 and text[0] == "'" and text[-1] == "'":
        return text[1:-1].replace("''", "'")
    if text in ("null", "Null", "NULL", "~"):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return text


def _is_seq_item(text):
    return text == "-" or text.startswith("- ")


def _parse_node(lines, i, indent):
    if i >= len(lines):
        return None, i
    if _is_seq_item(lines[i][1]):
        return _parse_seq(lines, i, lines[i][0])
    return _parse_map(lines, i, lines[i][0])


def _parse_seq(lines, i, ind):
    result = []
    while i < len(lines) and lines[i][0] == ind and _is_seq_item(lines[i][1]):
        rest = lines[i][1][1:]
        offset = len(rest) - len(rest.lstrip(" ")) + 1
        rest = rest.strip()
        if rest == "":
            if i + 1 < len(lines) and lines[i + 1][0] > ind:
                value, i = _parse_node(lines, i + 1, lines[i + 1][0])
            else:
                value, i = None, i + 1
            result.append(value)
        elif _is_seq_item(rest) or _find_key_sep(rest) != -1:
            lines[i] = [ind + offset, rest]
            value, i = _parse_node(lines, i, ind + offset)
            result.append(value)
        else:
            result.append(_scalar(rest))
            i += 1
    return result, i


def _parse_map(lines, i, ind):
    result = {}
    while i < len(lines) and lines[i][0] == ind and not _is_seq_item(lines[i][1]):
        text = lines[i][1]
        sep = _find_key_sep(text)
        assert sep != -1, "unparseable YAML line: " + repr(text)
        key = _scalar(text[:sep])
        rest = text[sep + 1:].strip()
        if rest == "":
            nxt = i + 1
            if nxt < len(lines) and (
                lines[nxt][0] > ind or (lines[nxt][0] == ind and _is_seq_item(lines[nxt][1]))
            ):
                value, i = _parse_node(lines, nxt, lines[nxt][0])
            else:
                value, i = None, nxt
        elif rest in ("|", "|-", ">", ">-"):
            nxt = i + 1
            chunk = []
            while nxt < len(lines) and lines[nxt][0] > ind:
                chunk.append(lines[nxt][1])
                nxt += 1
            value = ("\n" if rest.startswith("|") else " ").join(chunk)
            i = nxt
        else:
            value = _scalar(rest)
            i += 1
        result[key] = value
    return result, i


def parse_yaml(text):
    lines = _prepare_lines(text)
    if not lines:
        return None
    value, _ = _parse_node(lines, 0, lines[0][0])
    return value


# ---------------------------------------------------------------------------
# Catalog fixture
# ---------------------------------------------------------------------------


def _column(name, type_, nullable):
    return {
        "name": name, "type": type_, "nullable": nullable, "default": None,
        "identity": False, "description": "", "classification": None, "tags": [],
        "accepted_values": None, "meta": {}, "renamed_from": None,
    }


def _node(unique_id, name, schema, columns, primary_key, foreign_keys):
    return {
        "unique_id": unique_id, "resource_type": "table", "package": None,
        "name": name, "database": None, "schema": schema, "source_name": None,
        "description": "", "subject_area": None, "tags": [], "owner": None,
        "meta": {}, "columns": columns, "primary_key": primary_key,
        "unique_keys": [], "foreign_keys": foreign_keys, "checks": [],
        "indexes": [], "physical": {}, "grants": [], "renamed_from": None,
        "original_file_path": None,
    }


def _build_catalog(mt):
    customer = _node(
        "table.core.customer", "customer", "core",
        [_column("id", "bigint", False), _column("name", "varchar(100)", True)],
        {"name": "pk_customer", "columns": ["id"], "enforcement": "auto"},
        [],
    )
    orders = _node(
        "table.core.orders", "orders", "core",
        [
            _column("id", "bigint", False),
            _column("customer_id", "bigint", False),
            _column("missing_id", "bigint", True),
        ],
        {"name": "pk_orders", "columns": ["id"], "enforcement": "auto"},
        [
            {
                "name": "fk_o", "columns": ["customer_id"],
                "ref_unique_id": "table.core.customer", "referenced_columns": ["id"],
                "on_delete": "cascade", "on_update": "no_action",
                "cardinality": "many_to_one", "optional": False, "enforcement": "auto",
            },
            {
                "name": "fk_m", "columns": ["missing_id"],
                "ref_unique_id": "table.other.missing", "referenced_columns": ["id"],
                "on_delete": "no_action", "on_update": "no_action",
                "cardinality": "many_to_one", "optional": True, "enforcement": "auto",
            },
        ],
    )
    data = {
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
    return mt.manifest_from_dict(data)


def test_ac_rev_002_foreign_keys_written_as_refs():
    mt = _load_manifest_types()
    catalog = _build_catalog(mt)

    files = reverse_engineer.to_model_files(catalog)

    assert isinstance(files, dict)
    orders_paths = [
        p for p in files if p.replace("\\", "/").split("/")[-1] == "orders.yml"
    ]
    assert len(orders_paths) == 1, sorted(files)
    assert orders_paths[0].replace("\\", "/") == "core/orders.yml"

    doc = parse_yaml(files[orders_paths[0]])
    assert isinstance(doc, dict), doc
    entities = doc.get("entities") or []
    orders = [e for e in entities if isinstance(e, dict) and e.get("name") == "orders"]
    assert len(orders) == 1, doc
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
    assert expected in fks, fks

    others = [fk for fk in fks if fk != expected]
    assert len(others) == 1, fks
    missing = others[0]
    assert missing.get("references") == "ref('missing')", missing
    assert missing.get("columns") == ["missing_id"], missing
    assert "on_delete" not in missing, missing
    assert "on_update" not in missing, missing