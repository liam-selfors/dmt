# hotdocs-criterion: sha256:b1219eec859c97a582b191e91f53c4284e6d7e74a5d8cc324fe94d2792aa697c
"""AC-DBTX-003: with contracts=True, export returns contract YAML and staging SQL."""

import importlib.util
import sys
from pathlib import Path

import dbt_exporter


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dbt_exporter.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


# ---------------------------------------------------------------------------
# Minimal YAML-subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars). No third-party packages.
# ---------------------------------------------------------------------------


def _bracket_depth(text):
    depth = 0
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if ch in "\"'" and (i == 0 or text[i - 1] in " [{,:"):
                quote = ch
            elif ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
            elif ch == "#" and (i == 0 or text[i - 1] == " "):
                break
        i += 1
    return depth


def _strip_comment(text):
    quote = None
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    i += 2
                    continue
                quote = None
        else:
            if ch in "\"'" and (i == 0 or text[i - 1] in " [{,:-"):
                quote = ch
            elif ch == "#" and (i == 0 or text[i - 1] == " "):
                return text[:i].rstrip()
        i += 1
    return text.rstrip()


def _tokenize(text):
    raw = text.split("\n")
    lines = []
    i = 0
    while i < len(raw):
        line = raw[i]
        i += 1
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped in ("---", "..."):
            continue
        indent = len(line) - len(line.lstrip(" "))
        content = _strip_comment(line.strip())
        while _bracket_depth(content) > 0 and i < len(raw):
            content = content + " " + _strip_comment(raw[i].strip())
            i += 1
        lines.append([indent, content])
    return lines


def _is_seq(content):
    return content == "-" or content.startswith("- ")


def _split_key(content):
    if not content or content[0] in "[{":
        return None
    quote = None
    i = 0
    while i < len(content):
        ch = content[i]
        if quote:
            if quote == '"' and ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        else:
            if ch in "\"'" and i == 0:
                quote = ch
            elif ch == ":" and (i + 1 == len(content) or content[i + 1] == " "):
                key = content[:i].strip()
                rest = content[i + 1:].strip()
                if key[:1] in "\"'":
                    key = _parse_scalar(key)
                return key, rest
        i += 1
    return None


def _plain(text):
    t = text.strip()
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if t in ("null", "Null", "NULL", "~", ""):
        return None
    try:
        return int(t)
    except ValueError:
        pass
    try:
        if any(c.isdigit() for c in t):
            return float(t)
    except ValueError:
        pass
    return t


def _read_quoted(s, pos):
    q = s[pos]
    pos += 1
    out = []
    while pos < len(s):
        ch = s[pos]
        if q == '"' and ch == "\\":
            nxt = s[pos + 1]
            out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}.get(nxt, nxt))
            pos += 2
            continue
        if ch == q:
            if q == "'" and pos + 1 < len(s) and s[pos + 1] == "'":
                out.append("'")
                pos += 2
                continue
            return "".join(out), pos + 1
        out.append(ch)
        pos += 1
    raise ValueError("unterminated quoted string: " + s)


def _skip_ws(s, pos):
    while pos < len(s) and s[pos] == " ":
        pos += 1
    return pos


def _parse_flow(s, pos):
    pos = _skip_ws(s, pos)
    ch = s[pos]
    if ch == "{":
        result = {}
        pos = _skip_ws(s, pos + 1)
        if s[pos] == "}":
            return result, pos + 1
        while True:
            key, pos = _parse_flow(s, pos)
            pos = _skip_ws(s, pos)
            if pos < len(s) and s[pos] == ":":
                value, pos = _parse_flow(s, pos + 1)
            else:
                value = None
            result[key] = value
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos = _skip_ws(s, pos + 1)
                if s[pos] == "}":
                    return result, pos + 1
                continue
            if s[pos] == "}":
                return result, pos + 1
            raise ValueError("bad flow mapping: " + s)
    if ch == "[":
        result = []
        pos = _skip_ws(s, pos + 1)
        if s[pos] == "]":
            return result, pos + 1
        while True:
            value, pos = _parse_flow(s, pos)
            result.append(value)
            pos = _skip_ws(s, pos)
            if s[pos] == ",":
                pos = _skip_ws(s, pos + 1)
                if s[pos] == "]":
                    return result, pos + 1
                continue
            if s[pos] == "]":
                return result, pos + 1
            raise ValueError("bad flow sequence: " + s)
    if ch in "\"'":
        return _read_quoted(s, pos)
    start = pos
    while pos < len(s):
        c = s[pos]
        if c in ",]}":
            break
        if c == ":" and (pos + 1 == len(s) or s[pos + 1] in " ,]}"):
            break
        pos += 1
    return _plain(s[start:pos]), pos


def _parse_scalar(text):
    t = text.strip()
    if not t:
        return None
    if t[0] in "[{\"'":
        value, _ = _parse_flow(t, 0)
        return value
    if t in ("|", ">", "|-", ">-"):
        raise ValueError("block scalars are not supported")
    return _plain(t)


def _parse_block(lines, i):
    indent, content = lines[i]
    if _is_seq(content):
        return _parse_seq(lines, i, indent)
    if _split_key(content) is not None:
        return _parse_map(lines, i, indent)
    return _parse_scalar(content), i + 1


def _parse_seq(lines, i, indent):
    items = []
    while i < len(lines) and lines[i][0] == indent and _is_seq(lines[i][1]):
        content = lines[i][1]
        rest = content[1:]
        rest_stripped = rest.lstrip(" ")
        if not rest_stripped:
            i += 1
            if i < len(lines) and lines[i][0] > indent:
                value, i = _parse_block(lines, i)
            else:
                value = None
            items.append(value)
            continue
        new_indent = indent + 1 + (len(rest) - len(rest_stripped))
        lines[i] = [new_indent, rest_stripped]
        value, i = _parse_block(lines, i)
        items.append(value)
    return items, i


def _parse_map(lines, i, indent):
    result = {}
    while i < len(lines) and lines[i][0] == indent and not _is_seq(lines[i][1]):
        split = _split_key(lines[i][1])
        if split is None:
            break
        key, rest = split
        i += 1
        if rest:
            result[key] = _parse_scalar(rest)
            continue
        if i < len(lines) and (
            lines[i][0] > indent or (lines[i][0] == indent and _is_seq(lines[i][1]))
        ):
            value, i = _parse_block(lines, i)
            result[key] = value
        else:
            result[key] = None
    return result, i


def parse_yaml(text):
    lines = _tokenize(text)
    if not lines:
        return None
    value, _ = _parse_block(lines, 0)
    return value


# ---------------------------------------------------------------------------


def _build_manifest(mt):
    customer = mt.Node(
        unique_id="entity.shop.customer",
        resource_type="entity",
        package="shop",
        name="customer",
        schema="core",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="email", type="string(320)", nullable=False),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"]),
        checks=[mt.Check(name="ck_customer_email", expression="length(email) > 3")],
        original_file_path="models/customer.yml",
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name="shop",
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"entity.shop.customer": customer},
    )


def test_ac_dbtx_003_contracts_and_staging_sql():
    mt = _load_dep("manifest-types")
    dc = _load_dep("dialect-core")
    manifest = _build_manifest(mt)
    dialect = dc.BaseDialect()

    files = dbt_exporter.export(manifest, dialect, contracts=True)

    assert "models/core/_contracts.yml" in files, sorted(files)
    assert "models/core/stg_customer.sql" in files, sorted(files)

    doc = parse_yaml(files["models/core/_contracts.yml"])
    models = doc["models"]
    matching = [m for m in models if m.get("name") == "stg_customer"]
    assert len(matching) == 1, models
    model = matching[0]

    assert model["config"]["contract"]["enforced"] is True

    columns = {c["name"]: c for c in model["columns"]}
    assert "email" in columns and "id" in columns, columns

    assert columns["email"]["constraints"] == [
        {"type": "not_null", "warn_unsupported": False},
        {"type": "check", "expression": "length(email) > 3", "warn_unsupported": False},
    ]
    assert {"type": "primary_key", "warn_unsupported": False} in columns["id"]["constraints"]

    assert files["models/core/stg_customer.sql"] == (
        "select\n    id,\n    email\nfrom {{ source('core', 'customer') }}\n"
    )