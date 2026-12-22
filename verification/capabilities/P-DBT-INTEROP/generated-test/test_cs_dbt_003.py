# hotdocs-criterion: sha256:17f7551fce54feecdb90648d3e7fe36e2b636f12fb3e03fd8760848abf92db51
"""CS-DBT-003: a Jinja-escaped entity description survives `dmt dbt export`.

Given a compiled project whose entity customer has the description
  "Total {% raw %}{{ 7 * 7 }}{% endraw %}" in its model file
When "dmt dbt export --out <dir>" runs
Then the customer table's description in <dir>'s sources YAML, rendered
  with Jinja, is "Total {{ 7 * 7 }}"
"""

import json
import os
import re
from pathlib import Path

import dbt_exporter  # noqa: F401
import dbt_importer  # noqa: F401
import deploy_task  # noqa: F401
import docs_task  # noqa: F401
import interop_task
import project_config


EXPECTED = "Total " + "{{" + " 7 * 7 " + "}}"
RAW_OPEN = "{" + "% raw %" + "}"
RAW_CLOSE = "{" + "% endraw %" + "}"
MODEL_DESCRIPTION = "Total " + RAW_OPEN + "{{" + " 7 * 7 " + "}}" + RAW_CLOSE


def write_project(project_dir):
    project_dir = Path(project_dir)
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    (models / "customer.yml").write_text(
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    description: " + json.dumps(MODEL_DESCRIPTION) + "\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string\n",
        encoding="utf-8",
    )


def indent_of(line):
    return len(line) - len(line.lstrip(" "))


def decode_double_quoted(body):
    out = []
    i = 0
    simple = {
        "\\": "\\", '"': '"', "/": "/", "n": "\n", "t": "\t", "r": "\r",
        "0": "\0", "a": "\a", "b": "\b", "e": "\x1b", "f": "\f", "v": "\v",
        " ": " ", "N": "\x85", "_": "\xa0", "L": "\u2028", "P": "\u2029",
    }
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            if nxt in simple:
                out.append(simple[nxt])
                i += 2
                continue
            widths = {"x": 2, "u": 4, "U": 8}
            if nxt in widths:
                w = widths[nxt]
                out.append(chr(int(body[i + 2:i + 2 + w], 16)))
                i += 2 + w
                continue
            out.append(nxt)
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def read_quoted(first, following, quote):
    """Read a possibly multi-line quoted scalar starting at `first`."""
    pieces = [first[1:]]
    idx = 0

    def closing_pos(text):
        j = 0
        while j < len(text):
            c = text[j]
            if quote == '"' and c == "\\":
                j += 2
                continue
            if c == quote:
                if quote == "'" and j + 1 < len(text) and text[j + 1] == "'":
                    j += 2
                    continue
                return j
            j += 1
        return -1

    while True:
        pos = closing_pos(pieces[-1])
        if pos >= 0:
            pieces[-1] = pieces[-1][:pos]
            break
        assert idx < len(following), "unterminated quoted scalar"
        pieces.append(following[idx].strip())
        idx += 1
    # Fold line breaks: a single break becomes a space, empty lines become newlines.
    folded = ""
    for n, piece in enumerate(pieces):
        stripped = piece.strip() if n else piece.rstrip()
        if n == 0:
            folded = stripped
        elif stripped == "":
            folded += "\n"
        else:
            if folded.endswith("\n") or folded == "":
                folded += stripped
            else:
                folded += " " + stripped
    if quote == "'":
        return folded.replace("''", "'")
    return decode_double_quoted(folded)


def read_scalar(rest, following, key_indent):
    rest = rest.strip()
    if rest.startswith('"') or rest.startswith("'"):
        return read_quoted(rest, following, rest[0])
    if rest.startswith("|") or rest.startswith(">"):
        block = []
        for line in following:
            if line.strip() == "":
                block.append("")
                continue
            if indent_of(line) <= key_indent:
                break
            block.append(line)
        non_empty = [l for l in block if l.strip()]
        base = min(indent_of(l) for l in non_empty) if non_empty else 0
        body = [l[base:] if l.strip() else "" for l in block]
        while body and body[-1] == "":
            body.pop()
        if rest.startswith("|"):
            return "\n".join(body)
        return " ".join(body)
    value = re.sub(r"\s+#.*$", "", rest)
    for line in following:
        if line.strip() == "" or indent_of(line) <= key_indent:
            break
        value += " " + line.strip()
    return value.strip()


def find_table_description(text, table_name):
    lines = text.splitlines()
    pattern = re.compile(
        r"^(\s*)-\s+name:\s*(?:" + re.escape(table_name) + r"|'"
        + re.escape(table_name) + r"'|\"" + re.escape(table_name) + r"\")\s*$"
    )
    for i, line in enumerate(lines):
        m = pattern.match(line)
        if not m:
            continue
        dash_indent = len(m.group(1))
        content_indent = line.index("name:")
        # Must be a table entry: preceded (at shallower indent) by "tables:".
        parent = None
        for j in range(i - 1, -1, -1):
            if lines[j].strip() and indent_of(lines[j]) < dash_indent:
                parent = lines[j].strip()
                break
            if lines[j].strip() and indent_of(lines[j]) == dash_indent and not lines[j].lstrip().startswith("-"):
                parent = lines[j].strip()
                break
        if parent is not None and not parent.startswith("tables:"):
            continue
        for k in range(i + 1, len(lines)):
            cur = lines[k]
            if not cur.strip():
                continue
            ind = indent_of(cur)
            if ind < content_indent:
                break
            if ind == content_indent and cur.strip().startswith("description:"):
                rest = cur.strip()[len("description:"):]
                return read_scalar(rest, lines[k + 1:], content_indent)
        return None
    return None


def render_jinja(text):
    try:
        import jinja2  # installed: dmt renders project files with Jinja
    except ImportError:
        return project_config.render_text(text)
    return jinja2.Environment().from_string(text).render()


def test_cs_dbt_003_escaped_description_renders_back(tmp_path, capsys):
    project_dir = tmp_path / "project"
    write_project(project_dir)
    out_dir = tmp_path / "dbt_out"

    argv = [
        "dbt", "export", "--out", str(out_dir),
        "--project-dir", str(project_dir),
        "--profiles-dir", str(project_dir),
    ]
    code = interop_task.main(argv)
    captured = capsys.readouterr()
    assert code == 0, "dmt dbt export failed: " + repr(captured.out + captured.err)

    sources_dir = out_dir / "sources"
    assert sources_dir.is_dir(), "no sources directory under " + repr(str(out_dir))
    files = sorted(sources_dir.glob("*.yml"))
    assert files, "no sources YAML written"

    description = None
    found_in = None
    for path in files:
        text = path.read_text(encoding="utf-8")
        if not re.search(r"(?m)^\s*-\s+name:\s*['\"]?customer['\"]?\s*$", text):
            continue
        description = find_table_description(text, "customer")
        found_in = path
        if description is not None:
            break

    assert found_in is not None, "customer table not found in sources YAML " + repr(
        [os.fspath(p) for p in files]
    )
    assert description is not None, "customer table has no description in " + repr(
        found_in.read_text(encoding="utf-8")
    )
    rendered = render_jinja(description)
    assert rendered == EXPECTED, (
        "raw description " + repr(description) + " rendered to " + repr(rendered)
    )