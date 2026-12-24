# hotdocs-criterion: sha256:6892879b2508f338365960129cad908b4aa6dd49a6232a4a6a1569a608de6993
"""CS-MAC-002: an unresolved ref('missing_entity') fails "dmt compile".

Given a project in which an entity references ref('missing_entity')
When "dmt compile" runs
Then it exits 1, writes no manifest, and the error names the model file,
  its line, and "missing_entity"
"""

import re
from pathlib import Path

import compile_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: shop.duckdb\n"
    "      schema: main\n"
)

# Line numbers (1-based) are noted on the right.
MODEL_LINES = [
    "version: 1",                                    # 1
    "entities:",                                     # 2
    "  - name: orders",                              # 3
    "    columns:",                                  # 4
    "      - name: id",                              # 5
    "        type: bigint",                          # 6
    "        primary_key: true",                     # 7
    "      - name: customer_id",                     # 8
    "        type: bigint",                          # 9
    "        references: \"ref('missing_entity')\"",  # 10
]
COLUMN_LINE = 8
REFERENCES_LINE = 10


def _make_project(root):
    (root / "dmt_project.yml").write_text(PROJECT_YML)
    (root / "profiles.yml").write_text(PROFILES_YML)
    models = root / "models"
    models.mkdir()
    (models / "orders.yml").write_text("\n".join(MODEL_LINES) + "\n")


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capsys):
    project = tmp_path / "shop"
    project.mkdir()
    _make_project(project)

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(project)

    code = compile_task.main(
        [
            "compile",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
            "--log-format",
            "text",
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert code == 1, "expected exit 1, got " + repr(code) + "; output:\n" + output

    assert not (project / "target" / "manifest.json").exists(), (
        "a manifest was written despite the compile error"
    )

    assert "missing_entity" in output, output
    assert "orders.yml" in output, output

    # The error line names the model file, its line, and "missing_entity".
    pattern = re.compile(r"models/orders\.yml:(\d+)")
    matched_lines = []
    for text_line in output.splitlines():
        if "missing_entity" not in text_line:
            continue
        for m in pattern.finditer(text_line):
            matched_lines.append(int(m.group(1)))
    assert matched_lines, (
        "no error line names models/orders.yml:<line> together with "
        "missing_entity; output:\n" + output
    )
    assert any(COLUMN_LINE <= n <= REFERENCES_LINE for n in matched_lines), (
        "error line number " + repr(matched_lines) + " does not point at the "
        "referencing column (lines " + repr(COLUMN_LINE) + "-"
        + repr(REFERENCES_LINE) + "); output:\n" + output
    )