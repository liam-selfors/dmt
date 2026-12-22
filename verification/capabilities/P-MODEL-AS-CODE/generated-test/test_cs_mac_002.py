# hotdocs-criterion: sha256:024a4008c51b22e0ce8d209f61fd4ce05bc049255adad5127d7e0a3f8f81ede4
"""CS-MAC-002: an unresolved ref('missing_entity') fails "dmt compile".

Given a project in which an entity references ref('missing_entity')
When "dmt compile" runs
Then it exits 1, writes no manifest, and the error names the model file,
  its line, and "missing_entity"
"""

import logging
import os
import re

import compile_task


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

# The line of the references value, and the line where the column holding it starts.
REFERENCES_LINE = 10
COLUMN_LINE = 8


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root):
    project_dir = os.path.join(str(root), "shop")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr("shop.duckdb") + "\n"
        + "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "orders.yml"),
        "\n".join(MODEL_LINES) + "\n",
    )
    return project_dir


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capfd, caplog):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = _build_project(tmp_path)
    monkeypatch.chdir(project_dir)

    caplog.set_level(logging.DEBUG)
    code = compile_task.main(
        ["compile", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out, err = capfd.readouterr()
    text = out + "\n" + err + "\n" + caplog.text

    assert code == 1, "expected exit 1, got " + repr(code) + "; output:\n" + text

    manifest_path = os.path.join(project_dir, "target", "manifest.json")
    assert not os.path.exists(manifest_path), "a manifest was written despite the error"

    assert "missing_entity" in text, "error does not name missing_entity:\n" + text

    normalized = text.replace("\\", "/")
    assert "models/orders.yml" in normalized, "error does not name the model file:\n" + text

    lines = [int(m) for m in re.findall(r"models/orders\.yml:(\d+)", normalized)]
    assert lines, "error does not give a line for the model file:\n" + text
    assert any(n in (REFERENCES_LINE, COLUMN_LINE) for n in lines), (
        "error line " + repr(lines) + " is not the reference's line "
        + repr(REFERENCES_LINE) + " (or its column's line " + repr(COLUMN_LINE) + "):\n" + text
    )

    # The line that names the file and line also names the missing entity.
    error_lines = [
        ln for ln in normalized.splitlines()
        if "models/orders.yml:" in ln and "missing_entity" in ln
    ]
    assert error_lines, "no single error line names file, line and missing_entity:\n" + text