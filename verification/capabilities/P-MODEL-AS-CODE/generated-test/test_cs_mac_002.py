# hotdocs-criterion: sha256:9aef26e13035a6a4630c52952e53f725f7a1698c2270cb5f65df351581de3355
"""CS-MAC-002: dmt compile with an unresolved ref('missing_entity').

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
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - {name: customer_id, type: bigint, references: \"ref('missing_entity')\"}\n"
)

PROJECT_TEXT = "name: shop\nconfig-version: 1\n"

PROFILES_TEXT = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: shop.duckdb\n"
    "      schema: main\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capsys):
    project_dir = tmp_path / "shop"
    project_dir.mkdir()
    _write(str(project_dir / "dmt_project.yml"), PROJECT_TEXT)
    _write(str(project_dir / "profiles.yml"), PROFILES_TEXT)
    _write(str(project_dir / "models" / "orders.yml"), MODEL_TEXT)

    # Sanity: the reference sits on the line we expect.
    lines = MODEL_TEXT.splitlines()
    assert "missing_entity" in lines[REF_LINE - 1]

    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(str(project_dir))

    code = compile_task.main(
        [
            "compile",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ]
    )
    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err

    assert code == 1, "expected exit 1, got " + repr(code) + "; output:\n" + output

    manifest_path = project_dir / "target" / "manifest.json"
    assert not manifest_path.exists(), "a manifest was written despite the error"

    assert "missing_entity" in output, output

    matching = [
        line
        for line in output.splitlines()
        if "missing_entity" in line and "orders.yml" in line
    ]
    assert matching, (
        "no error line names both the model file and missing_entity:\n" + output
    )

    pattern = re.compile(r"orders\.yml:(\d+)")
    found_lines = []
    for line in matching:
        for m in pattern.finditer(line):
            found_lines.append(int(m.group(1)))
    assert REF_LINE in found_lines, (
        "error does not name line "
        + repr(REF_LINE)
        + " of models/orders.yml; lines found: "
        + repr(found_lines)
        + "\n"
        + output
    )