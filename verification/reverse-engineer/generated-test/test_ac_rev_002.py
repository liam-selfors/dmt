# hotdocs-criterion: sha256:8f781503d033517ac9543c44ad42df175a40f44dc9b9406b2b36599a18cc6bae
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


def _dependency_path(slug):
    module_name = slug.replace("-", "_")
    gen = next(p for p in Path(reverse_engineer.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    return pkg


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    path = _dependency_path(slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


# ---------------------------------------------------------------------------
# Minimal YAML subset reader (block mappings/sequences, flow scalars lists)
# ---------------------------------------------------------------------------

def _strip_comment(s):
    out = []
    quote = None
    i = 0
    while i < len(s):
        c = s[i]
        if quote:
            out.append(c)
            if quote == "'" and c == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                if i + 1 < len(s):
                    out.append(s[i + 1])
                    i += 2
                    continue
            elif quote == '"' and c == '"':
                quote = None
        else:
            if c in ("'", '"') and (i == 0 or s[i - 1] in " [{,:-"):
                quote = c
            elif c == "#" and (i == 0 or s[i - 1] == " "):
                break
            out.append(c)
        i += 1
    return "".join(out).rstrip()


def _split_flow(s):
    items = []
    depth = 0
    quote = None
    cur = []
    i = 0
    while i < len(s):
        c = s[i]
        if quote:
            cur.append(c)
            if quote == "'" and c == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    cur.append("'")
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\" and i + 1 < len(s):
                cur.append(s[i + 1])
                i += 2
                continue
            elif quote == '"' and c == '"':
                quote = None
        elif c in ("'", '"'):
            quote = c
            cur.append(c)
        elif c in "[{":
            depth += 1
            cur.append(c)
        elif c in "]}":
            depth -= 1
            cur.append(c)
        elif c == "," and depth == 0:
            items.append("".join(cur).strip())
            cur = []
        else:
            cur.append(c)
        i += 1
    last = "".join(cur).strip()
    if last:
        items.append(last)
    return items


def _find_colon(s):
    quote = None
    depth = 0
    i = 0
    while i < len(s):
        c = s[i]
        if quote:
            if quote == "'" and c == "'":
                if i + 1 < len(s) and s[i + 1] == "'":
                    i += 2
                    continue
                quote = None
            elif quote == '"' and c == "\\":
                i += 2
                continue
            elif quote == '"' and c == '"':
                quote = None
        elif c in ("'", '"') and i == 0:
            quote = c
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
        elif c == ":" and depth == 0 and (i + 1 == len(s) or s[i + 1] == " "):
            return i
        i += 1
    return -1


def _scalar(s):
    s = s.strip()
    if s == "":
        return None
    if s.startswith("[") and s.endswith("]"):
        return [_scalar(x) for x in _split_flow(s[1:-1])]
    if s.startswith("{") and s.endswith("}"):
        out = {}
        for item in _split_flow(s[1:-1]):
            k = _find_colon(item)
            if k < 0:
                out[_scalar(item)] = None
            else:
                out[_scalar(item[:k])] = _scalar(item[k + 1:])
        return out
    if s.startswith("'") and s.endswith("'") and len(s) >= 2:
        return s[1:-1].replace("''", "'")
    if s.startswith('"') and s.endswith('"') and len(s) >= 2:
        try:
            return json.loads(s)
        except ValueError:
            return s[1:-1]
    if s in ("null", "~", "Null", "NULL"):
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
        return float(s)
    except ValueError:
        pass
    return s


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def _parse_block(lines, i, indent):
    if i >= len(lines):
        return None, i
    if _is_seq_item(lines[i][1]):
        result = []
        while i < len(lines) and lines[i][0] == indent and _is_seq_item(lines[i][1]):
            content = lines[i][1]
            rest = content[1:].lstrip(" ")
            if rest == "":
                i += 1
                if i < len(lines) and lines[i][0] > indent:
                    value, i = _parse_block(lines, i, lines[i][0])
                else:
                    value = None
                result.append(value)
            else:
                offset = len(content) - len(rest)
                new_indent = indent + offset
                if _is_seq_item(rest) or _find_colon(rest) >= 0 and not (rest.startswith("[") or rest.startswith("{")):
                    lines[i] = [new_indent, rest]
                    value, i = _parse_block(lines, i, new_indent)
                else:
                    value = _scalar(rest)
                    i += 1
                result.append(value)
        return result, i
    result = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq_item(lines[i][1]):
        content = lines[i][1]
        k = _find_colon(content)
        if k < 0:
            return _scalar(content), i + 1
        key = _scalar(content[:k])
        rest = content[k + 1:].strip()
        i += 1
        if rest == "" or rest in ("|", ">", "|-", ">-"):
            if rest in ("|", ">", "|-", ">-"):
                block = []
                while i < len(lines) and lines[i][0] > indent:
                    block.append(lines[i][1])
                    i += 1
                result[key] = ("\n" if rest.startswith("|") else " ").join(block)
            elif i < len(lines) and (
                lines[i][0] > indent or (lines[i][0] == indent and _is_seq_item(lines[i][1]))
            ):
                value, i = _parse_block(lines, i, lines[i][0])
                result[key] = value
            else:
                result[key] = None
        else:
            result[key] = _scalar(rest)
    return result, i


def parse_yaml(text):
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            return json.loads(stripped)
        except ValueError:
            pass
    lines = []
    for raw in text.splitlines():
        if raw.strip() in ("---", "...") or raw.strip() == "":
            continue
        no_comment = _strip_comment(raw)
        if no_comment.strip() == "":
            continue
        indent = len(no_comment) - len(no_comment.lstrip(" "))
        lines.append([indent, no_comment.strip()])
    if not lines:
        return None
    value, _ = _parse_block(lines, 0, lines[0][0])
    return value


# ---------------------------------------------------------------------------


def _build_catalog(mt):
    customer = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[mt.Column(name="id", type="bigint", nullable=False)],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        original_file_path=None,
    )
    orders = mt.Node(
        unique_id="table.core.orders",
        resource_type="table",
        package=None,
        name="orders",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="customer_id", type="bigint", nullable=False),
            mt.Column(name="missing_id", type="bigint", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_orders", columns=["id"]),
        foreign_keys=[
            mt.ForeignKey(
                name="fk_o",
                columns=["customer_id"],
                ref_unique_id="table.core.customer",
                referenced_columns=["id"],
                on_delete="cascade",
                on_update="no_action",
            ),
            mt.ForeignKey(
                name="fk_m",
                columns=["missing_id"],
                ref_unique_id="table.other.missing",
                referenced_columns=["id"],
            ),
        ],
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={customer.unique_id: customer, orders.unique_id: orders},
    )


def test_ac_rev_002_foreign_keys_written_with_ref_and_actions():
    mt = _load_dependency("manifest-types")
    catalog = _build_catalog(mt)

    files = reverse_engineer.to_model_files(catalog)
    assert isinstance(files, dict)

    orders_paths = [p for p in files if str(p).replace("\\", "/").endswith("orders.yml")]
    assert orders_paths, "no orders model file in " + repr(sorted(files))
    data = parse_yaml(files[orders_paths[0]])
    assert isinstance(data, dict)

    entities = data["entities"]
    orders = [e for e in entities if e["name"] == "orders"]
    assert len(orders) == 1
    fks = orders[0]["foreign_keys"]
    assert isinstance(fks, list)
    assert len(fks) == 2

    assert fks[0] == {
        "name": "fk_o",
        "columns": ["customer_id"],
        "references": "ref('customer')",
        "referenced_columns": ["id"],
        "on_delete": "cascade",
    }

    missing = fks[1]
    assert missing["references"] == "ref('missing')"
    assert missing["columns"] == ["missing_id"]
    assert missing.get("referenced_columns") == ["id"]
    assert "on_delete" not in missing
    assert "on_update" not in missing