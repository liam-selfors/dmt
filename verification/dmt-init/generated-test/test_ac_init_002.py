"""AC-INIT-002: scaffold("shop", <tmp>/shop) creates the documented files.

The test parses the created YAML as plain text. It deliberately avoids importing
any third-party YAML package, and uses a minimal indentation-based mapping
reader for the nested profiles.yml structure.
"""

import os
import re

import dmt_init


EXPECTED = [
    ".gitignore",
    "README.md",
    "dmt_project.yml",
    "models/example.yml",
    "profiles.yml",
]


def _strip_comment(line):
    out = []
    quote = None
    for ch in line:
        if quote:
            out.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            continue
        if ch == "#":
            break
        out.append(ch)
    return "".join(out).rstrip()


def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def _parse_mappings(text):
    """Parse nested block mappings (ignores list items) into dicts."""
    root = {}
    stack = [(-1, root)]
    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line.strip() or line.strip() == "---":
            continue
        indent = len(line) - len(line.lstrip(" "))
        body = line.strip()
        if body.startswith("- "):
            continue
        m = re.match(r"^([^:]+?):(\s+(.*))?$", body)
        if not m:
            continue
        key = _unquote(m.group(1))
        value = m.group(3)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1]
        if value is None or value.strip() == "":
            child = {}
            parent[key] = child
            stack.append((indent, child))
        else:
            parent[key] = _unquote(value)
    return root


def _read(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def test_scaffold_creates_documented_files(tmp_path):
    directory = os.path.join(str(tmp_path), "shop")

    result = dmt_init.scaffold("shop", directory)

    normalized = [str(p).replace("\\", "/") for p in result]
    assert normalized == EXPECTED

    for rel in EXPECTED:
        assert os.path.isfile(os.path.join(directory, *rel.split("/"))), rel

    # dmt_project.yml
    project_text = _read(os.path.join(directory, "dmt_project.yml"))
    project = _parse_mappings(project_text)
    assert project.get("name") == "shop"
    assert str(project.get("config-version")) == "1"

    # profiles.yml
    profiles_text = _read(os.path.join(directory, "profiles.yml"))
    profiles = _parse_mappings(profiles_text)
    dev = profiles["shop"]["outputs"]["dev"]
    assert dev["type"] == "duckdb"
    assert dev["schema"] == "main"

    # models/example.yml
    example_text = _read(os.path.join(directory, "models", "example.yml"))
    content = "\n".join(_strip_comment(l) for l in example_text.splitlines())
    assert re.search(r"\bcustomer\b", content)
    assert re.search(r"\borders\b", content)

    # The orders entity must come after (or alongside) customer declarations,
    # and customer_id must reference ref('customer').
    cid = content.find("customer_id")
    assert cid != -1, "orders.customer_id not declared"
    ref_match = re.search(r"""ref\(\s*['"]customer['"]\s*\)""", content[cid:])
    assert ref_match, "customer_id does not reference ref('customer')"
    segment_end = content.find("amount", cid)
    if segment_end != -1:
        assert cid + ref_match.start() < segment_end, (
            "ref('customer') is not attached to customer_id"
        )
    # customer_id belongs to orders: orders is declared before customer_id
    orders_pos = re.search(r"\borders\b", content).start()
    assert orders_pos < cid