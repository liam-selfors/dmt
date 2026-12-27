# hotdocs-criterion: sha256:7c5f5e0ed723936e6fdc9a24cd24255382bc23ede5b008455c5b0c2a0cd58ece
"""CS-DBT-003: a table description holding Jinja-escaped braces survives
`dmt dbt export` so that rendering the exported sources YAML with Jinja
yields the entity's description text, "Total {{ 7 * 7 }}"."""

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


EXPECTED = "Total " + "{" + "{ 7 * 7 }" + "}"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_project(project_dir):
    project_dir = Path(project_dir)
    (project_dir / "models").mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str(project_dir.resolve() / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
        encoding="utf-8",
    )
    raw_description = (
        "Total " + "{" + "% raw %" + "}" + "{" + "{ 7 * 7 }" + "}"
        + "{" + "% endraw %" + "}"
    )
    model_text = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    description: " + json.dumps(raw_description) + "\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string\n"
    )
    (project_dir / "models" / "customer.yml").write_text(model_text, encoding="utf-8")


def _common(project_dir):
    return ["--project-dir", str(project_dir), "--profiles-dir", str(project_dir)]


def _maybe_compile(project_dir):
    try:
        import compile_task  # type: ignore
    except ImportError:
        return
    code = compile_task.main(["compile"] + _common(project_dir))
    assert code == 0, "dmt compile failed with exit code " + repr(code)


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _parse_scalar(first, following, key_indent):
    """Parse a YAML scalar value starting with text `first`, with
    `following` lines available for block or multi-line scalars."""
    first = first.strip()
    if first.startswith("|") or first.startswith(">"):
        style = first[0]
        chomp = first[1:].strip()
        block = []
        for line in following:
            if line.strip() == "":
                block.append("")
                continue
            if _indent(line) <= key_indent:
                break
            block.append(line)
        while block and block[-1] == "":
            block.pop()
        nonblank = [b for b in block if b != ""]
        if not nonblank:
            return ""
        ind = min(_indent(b) for b in nonblank)
        lines = [b[ind:] if b else "" for b in block]
        if style == "|":
            text = "\n".join(lines)
        else:
            text = ""
            for i, ln in enumerate(lines):
                if i == 0:
                    text = ln
                elif ln == "":
                    text += "\n"
                elif text.endswith("\n") or text == "":
                    text += ln
                else:
                    text += " " + ln
        if "-" not in chomp:
            text += "\n"
        return text
    # Gather continuation lines for multi-line flow scalars.
    value = first
    if value.startswith("'") or value.startswith('"'):
        quote = value[0]

        def closed(v):
            if quote == "'":
                body = v[1:].replace("''", "")
                return "'" in body
            i = 1
            while i < len(v):
                if v[i] == "\\":
                    i += 2
                    continue
                if v[i] == '"':
                    return True
                i += 1
            return False

        idx = 0
        while not closed(value) and idx < len(following):
            value = value + " " + following[idx].strip()
            idx += 1
        if quote == "'":
            body = value[1:]
            end = 0
            out = []
            while end < len(body):
                ch = body[end]
                if ch == "'":
                    if end + 1 < len(body) and body[end + 1] == "'":
                        out.append("'")
                        end += 2
                        continue
                    break
                out.append(ch)
                end += 1
            return "".join(out)
        # double-quoted: find closing quote, decode with JSON rules
        i = 1
        while i < len(value):
            if value[i] == "\\":
                i += 2
                continue
            if value[i] == '"':
                break
            i += 1
        return json.loads(value[: i + 1])
    # plain scalar, possibly with continuation lines
    parts = [value]
    for line in following:
        if line.strip() == "" or _indent(line) <= key_indent:
            break
        stripped = line.strip()
        if re.match(r"^[A-Za-z_][\w-]*:(\s|$)", stripped) or stripped.startswith("- "):
            break
        parts.append(stripped)
    text = " ".join(parts)
    text = re.sub(r"\s+#.*$", "", text)
    return text.strip()


def _customer_table_description(yaml_text):
    lines = yaml_text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)- name:\s*(['\"]?)customer\2\s*$", line)
        if not m:
            continue
        item_indent = len(m.group(1))
        key_indent = item_indent + 2
        j = i + 1
        while j < len(lines):
            ln = lines[j]
            if ln.strip() == "" or ln.strip().startswith("#"):
                j += 1
                continue
            if _indent(ln) < key_indent:
                break
            if _indent(ln) == key_indent:
                km = re.match(r"^\s*description:(.*)$", ln)
                if km:
                    return True, _parse_scalar(km.group(1), lines[j + 1:], key_indent)
            j += 1
        return True, None
    return False, None


def _render_jinja(text):
    try:
        import jinja2  # type: ignore
    except ImportError:
        jinja2 = None
    if jinja2 is not None:
        return jinja2.Environment().from_string(text).render()
    return project_config.render_text(text)


def test_cs_dbt_003_description_survives_jinja_rendering(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    _write_project(project_dir)
    _maybe_compile(project_dir)

    out_dir = (project_dir / "dbt_out").resolve()
    code = interop_task.main(
        ["dbt", "export", "--out", str(out_dir)] + _common(project_dir)
    )
    assert code == 0, "dmt dbt export exited " + repr(code)

    candidates = []
    if out_dir.is_dir():
        candidates = sorted(
            p for p in out_dir.rglob("*") if p.suffix in (".yml", ".yaml") and p.is_file()
        )
    assert candidates, "no YAML files written under " + str(out_dir)

    description = None
    found = False
    for path in candidates:
        text = path.read_text(encoding="utf-8")
        if not re.search(r"^\s*sources:\s*$", text, re.MULTILINE):
            continue
        has_table, desc = _customer_table_description(text)
        if has_table:
            found = True
            description = desc
            break

    assert found, "no sources YAML under the out dir lists table customer"
    assert description is not None, "customer table has no description"
    assert isinstance(description, str)

    rendered = _render_jinja(description)
    assert rendered == EXPECTED, (
        "rendered description " + repr(rendered) + " != " + repr(EXPECTED)
        + " (raw: " + repr(description) + ")"
    )