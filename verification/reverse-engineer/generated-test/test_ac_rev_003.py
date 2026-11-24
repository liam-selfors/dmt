# hotdocs-criterion: sha256:023bcf70cd7d3257e3db0c255200f117a3db4c71b7f003262a5e30a225077df8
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
# Minimal YAML subset reader (block mappings/sequences, flow collections,
# quoted and plain scalars, block scalars). No third-party packages.
# ---------------------------------------------------------------------------

def _scalar(text):
    t = text.strip()
    if t == "" or t in ("~", "null", "Null", "NULL"):
        return None
    if t in ("true", "True", "TRUE"):
        return True
    if t in ("false", "False", "FALSE"):
        return False
    if t.startswith('"') and t.endswith('"') and len(t) >= 2:
        return json.loads(t)
    if t.startswith("'") and t.endswith("'") and len(t) >= 2:
        return t[1:-1].replace("''", "'")
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        pass
    return t


def _strip_comment(s):
    out = []
    quote = None
    i = 0
    while i < len(s):
        c = s[i]
        if quote:
            out.append(c)
            if quote == '"' and c == "\\" and i + 1 < len(s):
                out.append(s[i + 1])
                i += 2
                continue
            if c == quote:
                quote = None
        else:
            if c in ("'", '"'):
                quote = c
            elif c == "#" and (i == 0 or s[i - 1] in (" ", "\t")):
                break
            out.append(c)
        i += 1
    return "".join(out).rstrip()


def _parse_flow(text):
    pos = [0]

    def skip_ws():
        while pos[0] < len(text) and text[pos[0]] in " \t\r\n":
            pos[0] += 1

    def parse_value():
        skip_ws()
        if pos[0] >= len(text):
            return None
        c = text[pos[0]]
        if c == "[":
            pos[0] += 1
            items = []
            skip_ws()
            if pos[0] < len(text) and text[pos[0]] == "]":
                pos[0] += 1
                return items
            while True:
                items.append(parse_value())
                skip_ws()
                if pos[0] < len(text) and text[pos[0]] == ",":
                    pos[0] += 1
                    skip_ws()
                    if pos[0] < len(text) and text[pos[0]] == "]":
                        pos[0] += 1
                        return items
                    continue
                if pos[0] < len(text) and text[pos[0]] == "]":
                    pos[0] += 1
                    return items
                raise ValueError("bad flow sequence: " + repr(text))
        if c == "{":
            pos[0] += 1
            result = {}
            skip_ws()
            if pos[0] < len(text) and text[pos[0]] == "}":
                pos[0] += 1
                return result
            while True:
                key = parse_scalar_token(key_mode=True)
                skip_ws()
                if pos[0] < len(text) and text[pos[0]] == ":":
                    pos[0] += 1
                    val = parse_value()
                else:
                    val = None
                result[key] = val
                skip_ws()
                if pos[0] < len(text) and text[pos[0]] == ",":
                    pos[0] += 1
                    skip_ws()
                    if pos[0] < len(text) and text[pos[0]] == "}":
                        pos[0] += 1
                        return result
                    continue
                if pos[0] < len(text) and text[pos[0]] == "}":
                    pos[0] += 1
                    return result
                raise ValueError("bad flow mapping: " + repr(text))
        return parse_scalar_token(key_mode=False)

    def parse_scalar_token(key_mode):
        skip_ws()
        start = pos[0]
        if pos[0] < len(text) and text[pos[0]] in ("'", '"'):
            q = text[pos[0]]
            pos[0] += 1
            while pos[0] < len(text):
                ch = text[pos[0]]
                if q == '"' and ch == "\\":
                    pos[0] += 2
                    continue
                if ch == q:
                    if q == "'" and pos[0] + 1 < len(text) and text[pos[0] + 1] == "'":
                        pos[0] += 2
                        continue
                    pos[0] += 1
                    break
                pos[0] += 1
            return _scalar(text[start:pos[0]])
        while pos[0] < len(text):
            ch = text[pos[0]]
            if ch in ",]}":
                break
            if ch == ":" and (pos[0] + 1 >= len(text) or text[pos[0] + 1] in " ,]}"):
                break
            pos[0] += 1
        return _scalar(text[start:pos[0]])

    value = parse_value()
    return value


def _find_key_colon(content):
    quote = None
    depth = 0
    i = 0
    while i < len(content):
        c = content[i]
        if quote:
            if quote == '"' and c == "\\":
                i += 2
                continue
            if c == quote:
                quote = None
        else:
            if c in ("'", '"'):
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
            elif c == ":" and depth == 0 and (i + 1 == len(content) or content[i + 1] in " \t"):
                return i
        i += 1
    return -1


def _is_seq_item(content):
    return content == "-" or content.startswith("- ")


def parse_yaml(text):
    stripped = text.strip()
    if stripped.startswith("{") or stripped.startswith("["):
        try:
            return json.loads(stripped)
        except ValueError:
            pass
    raw = text.splitlines()
    lines = []
    for r in raw:
        if r.strip() in ("---", "..."):
            continue
        indent = len(r) - len(r.lstrip(" "))
        lines.append([indent, r[indent:], r])

    def is_blank(i):
        c = _strip_comment(lines[i][1]).strip()
        return c == ""

    clean = []
    for i in range(len(lines)):
        if is_blank(i):
            clean.append(None)
        else:
            clean.append([lines[i][0], _strip_comment(lines[i][1]), lines[i][2]])

    L = [x for x in clean]

    def next_nonblank(i):
        while i < len(L) and L[i] is None:
            i += 1
        return i

    def balanced(s):
        depth = 0
        quote = None
        k = 0
        while k < len(s):
            c = s[k]
            if quote:
                if quote == '"' and c == "\\":
                    k += 2
                    continue
                if c == quote:
                    quote = None
            elif c in ("'", '"'):
                quote = c
            elif c in "[{":
                depth += 1
            elif c in "]}":
                depth -= 1
            k += 1
        return depth <= 0

    def inline_value(rest, i, parent_indent):
        # returns (value, next_index)
        r = rest.strip()
        if r.startswith("|") or r.startswith(">"):
            folded = r.startswith(">")
            j = i + 1
            block = []
            while j < len(L):
                if L[j] is None:
                    block.append("")
                    j += 1
                    continue
                if L[j][0] <= parent_indent:
                    break
                block.append(L[j][2])
                j += 1
            while block and block[-1] == "":
                block.pop()
            nonempty = [b for b in block if b.strip()]
            ind = min((len(b) - len(b.lstrip(" ")) for b in nonempty), default=0)
            body = [b[ind:] for b in block]
            joined = (" " if folded else "\n").join(body)
            if not r.endswith("-"):
                joined += "\n"
            return joined, j
        if r.startswith("[") or r.startswith("{"):
            acc = r
            j = i + 1
            while not balanced(acc) and j < len(L):
                if L[j] is not None:
                    acc += " " + L[j][1].strip()
                j += 1
            return _parse_flow(acc), j
        return _scalar(r), i + 1

    def parse_node(i, min_indent):
        i = next_nonblank(i)
        if i >= len(L):
            return None, i
        ind = L[i][0]
        if ind < min_indent:
            return None, i
        if _is_seq_item(L[i][1]):
            return parse_seq(i, ind)
        if _find_key_colon(L[i][1]) >= 0:
            return parse_map(i, ind)
        return inline_value(L[i][1], i, ind - 1)

    def parse_seq(i, ind):
        items = []
        while True:
            i = next_nonblank(i)
            if i >= len(L) or L[i][0] != ind or not _is_seq_item(L[i][1]):
                break
            content = L[i][1]
            rest = content[1:]
            rest_stripped = rest.lstrip(" ")
            if rest_stripped == "":
                val, i = parse_node(i + 1, ind + 1)
                items.append(val)
                continue
            offset = 1 + (len(rest) - len(rest_stripped))
            if _is_seq_item(rest_stripped) or (
                _find_key_colon(rest_stripped) >= 0
                and not rest_stripped.startswith("[")
                and not rest_stripped.startswith("{")
            ):
                L[i] = [ind + offset, rest_stripped, " " * (ind + offset) + rest_stripped]
                val, i = parse_node(i, ind + offset)
                items.append(val)
                continue
            val, i = inline_value(rest_stripped, i, ind)
            items.append(val)
        return items, i

    def parse_map(i, ind):
        result = {}
        while True:
            i = next_nonblank(i)
            if i >= len(L) or L[i][0] != ind or _is_seq_item(L[i][1]):
                break
            content = L[i][1]
            c = _find_key_colon(content)
            if c < 0:
                break
            key = _scalar(content[:c])
            rest = content[c + 1:].strip()
            if rest == "":
                j = next_nonblank(i + 1)
                if j < len(L) and (L[j][0] > ind or (L[j][0] == ind and _is_seq_item(L[j][1]))):
                    val, i = parse_node(j, ind if L[j][0] == ind else ind + 1)
                else:
                    val, i = None, i + 1
            else:
                val, i = inline_value(rest, i, ind)
            result[key] = val
        return result, i

    value, _ = parse_node(0, 0)
    return value


# ---------------------------------------------------------------------------


def _build_catalog():
    mt = _load_manifest_types()
    node = mt.Node(
        unique_id="table.core.customer",
        resource_type="table",
        package=None,
        name="customer",
        database=None,
        schema="core",
        source_name=None,
        description="",
        columns=[
            mt.Column(name="id", type="bigint", nullable=False),
            mt.Column(name="email", type="string(320)", nullable=True),
        ],
        primary_key=mt.KeyConstraint(name="pk_customer", columns=["id"], enforcement="auto"),
        unique_keys=[],
        foreign_keys=[],
        checks=[],
        indexes=[mt.Index(name="ix_c", columns=["email"], unique=False)],
        physical={},
        grants=[],
        renamed_from=None,
        original_file_path=None,
    )
    return mt.Manifest(
        metadata=mt.new_metadata(),
        project_name=None,
        target_name="dev",
        adapter_type="duckdb",
        defaults={"enforcement": "auto", "strict_constraints": False},
        nodes={"table.core.customer": node},
    )


def _find_entity(files, name):
    for path, text in files.items():
        doc = parse_yaml(text)
        if not isinstance(doc, dict):
            continue
        for ent in doc.get("entities") or []:
            if isinstance(ent, dict) and ent.get("name") == name:
                return path, text, ent
    return None, None, None


def test_ac_rev_003_constraint_names_omitted_when_not_kept():
    catalog = _build_catalog()
    files = reverse_engineer.to_model_files(catalog, keep_constraint_names=False)
    assert isinstance(files, dict)
    assert files, "to_model_files returned no files"

    path, text, entity = _find_entity(files, "customer")
    assert entity is not None, "no entity 'customer' in output: " + repr(files)

    # Then: primary_key is ["id"] (short form, no name)
    assert entity.get("primary_key") == ["id"], repr(entity.get("primary_key"))

    # Then: the index has no name key
    indexes = entity.get("indexes")
    assert isinstance(indexes, list) and len(indexes) == 1, repr(indexes)
    index = indexes[0]
    assert isinstance(index, dict), repr(index)
    assert index.get("columns") == ["email"], repr(index)
    assert "name" not in index, repr(index)

    # The catalog's constraint names must not be written anywhere
    assert "pk_customer" not in text
    assert "ix_c" not in text