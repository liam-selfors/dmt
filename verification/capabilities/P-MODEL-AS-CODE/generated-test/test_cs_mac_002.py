# hotdocs-criterion: sha256:371e67e2cca8ff8b801b241585af9e255a10c18683aa34383da5d64887623f40
"""CS-MAC-002: an unresolved ref('missing_entity') fails "dmt compile".

Given a project in which an entity references ref('missing_entity')
When "dmt compile" runs
Then it exits 1, writes no manifest, and the error names the model file,
  its line, and "missing_entity"
"""

import os
import re

import compile_task


REF_LINE = 8

MODEL_TEXT = (
    "version: 1\n"                                   # 1
    "entities:\n"                                    # 2
    "  - name: orders\n"                             # 3
    "    columns:\n"                                 # 4
    "      - name: id\n"                             # 5
    "        type: bigint\n"                         # 6
    "        primary_key: true\n"                    # 7
    "      - references: \"ref('missing_entity')\"\n"  # 8: column item and ref start here
    "        name: customer_id\n"                    # 9
    "        type: bigint\n"                         # 10
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project_dir = os.path.join(str(root), "shop")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    db_path = os.path.join(project_dir, "shop.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
        + "      schema: main\n",
    )
    _write(os.path.join(project_dir, "models", "orders.yml"), MODEL_TEXT)
    return project_dir


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, capfd, caplog, monkeypatch):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project_dir = _make_project(tmp_path)

    code = compile_task.main(
        [
            "compile",
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
        ]
    )

    captured = capfd.readouterr()
    output = captured.out + "\n" + captured.err + "\n" + caplog.text

    assert code == 1, output

    manifest_path = os.path.join(project_dir, "target", "manifest.json")
    assert not os.path.exists(manifest_path), "a failed compile must write no manifest"

    assert "missing_entity" in output, output
    assert "models/orders.yml" in output, output

    line_pattern = re.compile(r"models/orders\.yml\D{1,3}" + str(REF_LINE) + r"\b")
    matching = [
        line
        for line in output.splitlines()
        if "missing_entity" in line and line_pattern.search(line)
    ]
    assert matching, (
        "expected an error naming models/orders.yml, line "
        + str(REF_LINE)
        + " and missing_entity; got:\n"
        + output
    )