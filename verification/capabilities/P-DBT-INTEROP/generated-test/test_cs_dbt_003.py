# hotdocs-criterion: sha256:52ed599891560298dd92948a0cca83e6a5c43f7fe635e9842993566307e82043
"""CS-DBT-003: a model description holding Jinja-escaped braces is exported
to dbt's sources YAML so that dbt, rendering it with Jinja, gets back the
literal text "Total {{ 7 * 7 }}"."""

import os
from pathlib import Path

import dbt_exporter  # noqa: F401
import dbt_importer  # noqa: F401
import deploy_task  # noqa: F401
import docs_task  # noqa: F401
import interop_task
import project_config


EXPECTED = "Total " + "{{" + " 7 * 7 " + "}}"


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(project_dir):
    _write(
        project_dir / "dmt_project.yml",
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        project_dir / "profiles.yml",
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: "
        + repr(str(project_dir / "dev.duckdb"))
        + "\n"
        + "      schema: main\n",
    )
    description = "Total " + "{%" + " raw " + "%}" + "{{" + " 7 * 7 " + "}}" + "{%" + " endraw " + "%}"
    _write(
        project_dir / "models" / "customer.yml",
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    description: "
        + '"'
        + description
        + '"'
        + "\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: name\n"
        + "        type: string\n",
    )


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _unquote_name(text):
    text = text.strip()
    if " #" in text and not text.startswith(("'", '"')):
        text = text.split(" #", 1)[0].strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1]
    return text


def _parse_single_quoted(text):
    assert text.startswith("'")
    out = []
    i = 1
    while i < len(text):
        ch = text[i]
        if ch == "'":
            if i + 1 < len(text) and text[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            return "".join(out), True
        out.append(ch)
        i += 1
    return "".join(out), False


def _parse_double_quoted(text):
    assert text.startswith('"')
    escapes = {"n": "\n", "t": "\t", "\\": "\\", '"': '"', "/": "/", "r": "\r", "0": "\0", " ": " "}
    out = []
    i = 1
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text):
            nxt = text[i + 1]
            out.append(escapes.get(nxt, nxt))
            i += 2
            continue
        if ch == '"':
            return "".join(out), True
        out.append(ch)
        i += 1
    return "".join(out), False


def _parse_scalar(lines, index, rest, key_indent):
    """Parse the YAML scalar that starts as `rest` on lines[index]."""
    rest = rest.strip()
    following = []
    j = index + 1
    while j < len(lines):
        ln = lines[j]
        if ln.strip() == "":
            following.append("")
            j += 1
            continue
        if _indent(ln) <= key_indent:
            break
        following.append(ln)
        j += 1
    while following and following[-1] == "":
        following.pop()

    if rest.startswith("'") or rest.startswith('"'):
        joined = rest
        value, closed = (_parse_single_quoted if rest.startswith("'") else _parse_double_quoted)(joined)
        k = 0
        while not closed and k < len(following):
            piece = following[k].strip()
            joined = joined + ("\n" if piece == "" else " " + piece)
            value, closed = (_parse_single_quoted if rest.startswith("'") else _parse_double_quoted)(joined)
            k += 1
        assert closed, "unterminated quoted scalar: " + repr(joined)
        return value

    if rest[:1] in ("|", ">"):
        style = rest[0]
        chomp = "-" if "-" in rest else ("+" if "+" in rest else "")
        block = [ln for ln in following]
        non_empty = [ln for ln in block if ln != ""]
        if not non_empty:
            return ""
        base = min(_indent(ln) for ln in non_empty)
        body = [ln[base:] if ln else "" for ln in block]
        if style == "|":
            text = "\n".join(body)
        else:
            parts = []
            for ln in body:
                if ln == "":
                    parts.append("\n")
                else:
                    if parts and parts[-1] != "\n":
                        parts.append(" ")
                    parts.append(ln)
            text = "".join(parts)
        if chomp == "-":
            return text
        return text + "\n"

    value = rest
    if " #" in value:
        value = value.split(" #", 1)[0]
    value = value.strip()
    for ln in following:
        piece = ln.strip()
        if piece == "":
            value = value + "\n"
        else:
            value = value + ("" if value.endswith("\n") else " ") + piece
    return value


def _customer_descriptions(text):
    """Every table-level description of a table named customer in a sources YAML."""
    lines = text.splitlines()
    found = []
    for i, line in enumerate(lines):
        stripped = line.lstrip(" ")
        if not stripped.startswith("- name:"):
            continue
        if _unquote_name(stripped[len("- name:"):]) != "customer":
            continue
        dash_indent = _indent(line)
        key_indent = dash_indent + 2
        j = i + 1
        while j < len(lines):
            ln = lines[j]
            if ln.strip() == "":
                j += 1
                continue
            ind = _indent(ln)
            if ind <= dash_indent:
                break
            body = ln.lstrip(" ")
            if ind == key_indent and body.startswith("description:"):
                found.append(_parse_scalar(lines, j, body[len("description:"):], key_indent))
            j += 1
    return found


def _render_jinja(text):
    try:
        import jinja2
    except ImportError:
        return project_config.render_text(text)
    return jinja2.Environment().from_string(text).render()


def test_cs_dbt_003_description_survives_jinja_rendering(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _make_project(project_dir)
    out_dir = project_dir / "dbt_out"

    code = interop_task.main(
        [
            "dbt",
            "export",
            "--out",
            str(out_dir),
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    assert code == 0

    sources_dir = out_dir / "sources"
    assert sources_dir.is_dir(), "no sources directory under " + str(out_dir)
    files = sorted(p for p in sources_dir.rglob("*") if p.is_file() and p.suffix in (".yml", ".yaml"))
    assert files, "no sources YAML written under " + str(sources_dir)

    descriptions = []
    for path in files:
        descriptions.extend(_customer_descriptions(path.read_text(encoding="utf-8")))

    assert len(descriptions) == 1, "expected one customer table description, found " + repr(descriptions)
    rendered = _render_jinja(descriptions[0])
    assert rendered == EXPECTED, (
        "raw description " + repr(descriptions[0]) + " rendered to " + repr(rendered)
    )