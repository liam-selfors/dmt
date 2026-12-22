# hotdocs-criterion: sha256:cea0e0fc067245f6cc3ece651baf566732feb2760cc744be7e0bbb5536a945d7
import os
import re

import compile_task


MODEL_FILE_LINES = [
    "version: 1",
    "entities:",
    "  - name: orders",
    "    columns:",
    "      - name: id",
    "        type: bigint",
    "        primary_key: true",
    "      - {name: customer_id, type: bigint, references: \"ref('missing_entity')\"}",
]
# 1-based line holding the column (and its references value) that names missing_entity
REF_LINE = 8


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _build_project(root):
    project = os.path.join(str(root), "proj")
    _write(
        os.path.join(project, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    duckdb_path = os.path.join(project, "shop.duckdb")
    _write(
        os.path.join(project, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(duckdb_path) + "\n"
        "      schema: main\n",
    )
    _write(
        os.path.join(project, "models", "orders.yml"),
        "\n".join(MODEL_FILE_LINES) + "\n",
    )
    return project


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capsys, caplog):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project = _build_project(tmp_path)
    monkeypatch.chdir(project)

    caplog.set_level("DEBUG")
    try:
        rc = compile_task.main(
            ["compile", "--project-dir", project, "--profiles-dir", project]
        )
    except SystemExit as exc:  # tolerate an implementation that exits
        rc = exc.code

    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err + "\n" + caplog.text

    # exits 1
    assert rc == 1, "expected exit code 1, got " + repr(rc) + "; output:\n" + output

    # writes no manifest
    assert not os.path.exists(os.path.join(project, "target", "manifest.json")), (
        "a manifest was written despite the compile error"
    )

    # the error names "missing_entity"
    assert "missing_entity" in output, output

    # the error names the model file
    assert "orders.yml" in output, output

    # the error names the line: some output line naming the model file
    # also carries the line number as a standalone number
    line_pattern = re.compile(r"(?<!\d)" + str(REF_LINE) + r"(?!\d)")
    matching = [
        ln for ln in output.splitlines()
        if "orders.yml" in ln and line_pattern.search(ln.split("orders.yml", 1)[1])
    ]
    assert matching, (
        "no error line names models/orders.yml together with line "
        + str(REF_LINE) + "; output:\n" + output
    )
    # and the error line naming the file and line is about missing_entity
    assert any("missing_entity" in ln for ln in matching) or re.search(
        r"orders\.yml:" + str(REF_LINE) + r"(?!\d)", output
    ), output