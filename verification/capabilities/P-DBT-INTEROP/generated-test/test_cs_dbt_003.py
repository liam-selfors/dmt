# hotdocs-criterion: sha256:bb79cd89c4aaeae918e1ca0ed51ace2f73a2b7263cd0e16431ee5c8d0bbf47ab
"""CS-DBT-003: a model description holding Jinja raw markup survives the
round trip through dmt's own rendering and back out to dbt.

The model file is rendered as Jinja before YAML parsing, so the entity's
description is "Total {{ 7 * 7 }}". dbt renders the exported sources YAML as
Jinja again, so the exported description must render to that same text and
not to "Total 49".
"""

import importlib
import json
import re
from pathlib import Path

import dbt_exporter  # noqa: F401
import dbt_importer  # noqa: F401
import deploy_task  # noqa: F401
import docs_task  # noqa: F401
import interop_task
import project_config


RAW_DESCRIPTION = "Total {% raw %}{{ 7 * 7 }}{% endraw %}"
EXPECTED = "Total {{ 7 * 7 }}"


def _write_project(project_dir):
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    db_path = str((project_dir / "dev.duckdb").resolve())
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + json.dumps(db_path) + "\n"
        + "      schema: main\n"
    )
    (project_dir / "profiles.yml").write_text(profiles, encoding="utf-8")
    models = project_dir / "models"
    models.mkdir(parents=True, exist_ok=True)
    model = (
        "version: 1\n"
        + "entities:\n"
        + "  - name: customer\n"
        + "    description: " + json.dumps(RAW_DESCRIPTION) + "\n"
        + "    columns:\n"
        + "      - name: customer_id\n"
        + "        type: bigint\n"
        + "        primary_key: true\n"
        + "      - name: email\n"
        + "        type: string\n"
    )
    (models / "customer.yml").write_text(model, encoding="utf-8")


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _unquote_name(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        return text[1:-1]
    return text


def _decode_double_quoted(body):
    try:
        return json.loads('"' + body + '"')
    except ValueError:
        return body.replace('\\"', '"').replace("\\\\", "\\")


def _parse_scalar(first, continuation):
    """Parse a YAML scalar whose first-line text is ``first`` and whose
    deeper-indented following lines are ``continuation``."""
    first = first.strip()
    if first.startswith("|") or first.startswith(">"):
        lines = [ln for ln in continuation]
        non_empty = [ln for ln in lines if ln.strip()]
        common = min((_indent(ln) for ln in non_empty), default=0)
        stripped = [ln[common:] if ln.strip() else "" for ln in lines]
        joiner = "\n" if first.startswith("|") else " "
        text = joiner.join(stripped)
        if "-" in first:
            return text.rstrip("\n")
        return text + "\n"
    pieces = [first] + [ln.strip() for ln in continuation]
    joined = " ".join(p for p in pieces if p != "")
    if joined.startswith('"'):
        end = len(joined) - 1
        while end > 0 and joined[end] != '"':
            end -= 1
        return _decode_double_quoted(joined[1:end])
    if joined.startswith("'"):
        end = len(joined) - 1
        while end > 0 and joined[end] != "'":
            end -= 1
        return joined[1:end].replace("''", "'")
    # Plain scalar: drop a trailing comment.
    return re.sub(r"\s+#.*$", "", joined).strip()


def _table_description(yaml_text, table_name):
    lines = yaml_text.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)-\s+name:\s*(.+?)\s*$", line)
        if not m or _unquote_name(m.group(2)) != table_name:
            continue
        dash_indent = len(m.group(1))
        content_indent = dash_indent + 2
        j = i + 1
        while j < len(lines):
            cur = lines[j]
            if cur.strip() == "":
                j += 1
                continue
            ind = _indent(cur)
            if ind <= dash_indent:
                break
            if ind == content_indent and cur.strip().startswith("description:"):
                first = cur.strip()[len("description:"):]
                cont = []
                k = j + 1
                while k < len(lines):
                    nxt = lines[k]
                    if nxt.strip() != "" and _indent(nxt) <= content_indent:
                        break
                    cont.append(nxt)
                    k += 1
                while cont and cont[-1].strip() == "":
                    cont.pop()
                return _parse_scalar(first, cont)
            j += 1
        return None
    return None


def _render_jinja(text):
    try:
        jinja2 = importlib.import_module("jinja2")
    except ImportError:
        jinja2 = None
    if jinja2 is not None:
        return jinja2.Environment().from_string(text).render()
    return project_config.render_text(text)


def test_cs_dbt_003_raw_jinja_description_survives_export(tmp_path):
    project_dir = tmp_path / "project"
    _write_project(project_dir)
    out_dir = tmp_path / "dbt_out"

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
    assert code == 0, "dmt dbt export exited " + repr(code)

    sources_dir = out_dir / "sources"
    assert sources_dir.is_dir(), "no sources directory under " + repr(str(out_dir))
    candidates = sorted(sources_dir.glob("*.yml"))
    preferred = sources_dir / "main.yml"
    if preferred in candidates:
        candidates.remove(preferred)
        candidates.insert(0, preferred)
    assert candidates, "no sources YAML written under " + repr(str(sources_dir))

    description = None
    found_in = None
    for path in candidates:
        text = path.read_text(encoding="utf-8")
        description = _table_description(text, "customer")
        if description is not None:
            found_in = path
            break

    assert found_in is not None, (
        "no description for table customer in any sources YAML: "
        + repr([str(p) for p in candidates])
    )

    rendered = _render_jinja(description)
    assert rendered == EXPECTED, (
        "exported description "
        + repr(description)
        + " in "
        + repr(str(found_in))
        + " renders to "
        + repr(rendered)
        + ", expected "
        + repr(EXPECTED)
    )