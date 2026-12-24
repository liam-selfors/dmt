# hotdocs-criterion: sha256:3089a9173a0f4db89d1ab01c74777c61ffd712f05038ca1ca28e2a3fc56256fe
"""CS-MAC-002: a ref to a missing entity fails compile.

Given a project in which an entity references ref('missing_entity')
When "dmt compile" runs
Then it exits 1, writes no manifest, and the error names the model file,
  its line, and "missing_entity"
"""

import os
import re

import compile_task


MODEL_TEXT = (
    "version: 1\n"                                   # 1
    "entities:\n"                                    # 2
    "  - name: orders\n"                             # 3
    "    columns:\n"                                 # 4
    "      - name: id\n"                             # 5
    "        type: bigint\n"                         # 6
    "        primary_key: true\n"                    # 7
    "      - name: customer_id\n"                    # 8
    "        type: bigint\n"                         # 9
    "        references: \"ref('missing_entity')\"\n"  # 10
)

# The line of the references value; the column item's own start line is
# also accepted as "its line".
REFERENCES_LINE = 10
COLUMN_LINE = 8


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project = os.path.join(str(root), "proj")
    os.makedirs(os.path.join(project, "models"))
    _write(
        os.path.join(project, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    db_path = os.path.join(project, "shop.duckdb")
    _write(
        os.path.join(project, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(os.path.join(project, "models", "orders.yml"), MODEL_TEXT)
    return project


def test_cs_mac_002_missing_ref_fails_compile(tmp_path, monkeypatch, capfd):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project = _make_project(tmp_path)
    monkeypatch.chdir(project)

    code = compile_task.main(
        ["compile", "--project-dir", project, "--profiles-dir", project]
    )
    captured = capfd.readouterr()
    output = captured.out + "\n" + captured.err

    assert code == 1, output

    manifest_path = os.path.join(project, "target", "manifest.json")
    assert not os.path.exists(manifest_path), output

    matching = []
    for line in output.splitlines():
        if "missing_entity" not in line or "orders.yml" not in line:
            continue
        m = re.search(r"orders\.yml[^0-9\n]*?(\d+)", line)
        if m and int(m.group(1)) in (REFERENCES_LINE, COLUMN_LINE):
            matching.append(line)
    assert matching, (
        "expected an error line naming models/orders.yml, its line and "
        "'missing_entity'; got:\n" + output
    )