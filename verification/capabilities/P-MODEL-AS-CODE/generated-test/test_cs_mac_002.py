# hotdocs-criterion: sha256:6fd1bca5068e6e93f44fd5f21d956b53742f5cd1cc5636c50bb9b2dbb40cf0db
import re
from pathlib import Path

import compile_task


MODEL_TEXT = (
    "version: 1\n"                                  # line 1
    "entities:\n"                                   # line 2
    "  - name: orders\n"                            # line 3
    "    columns:\n"                                # line 4
    "      - name: id\n"                            # line 5
    "        type: bigint\n"                        # line 6
    "        primary_key: true\n"                   # line 7
    "      - name: customer_id\n"                   # line 8
    "        type: bigint\n"                        # line 9
    "        references: \"ref('missing_entity')\"\n"  # line 10
)

COLUMN_LINE = 8
REFERENCES_LINE = 10


def _make_project(root):
    (root / "dmt_project.yml").write_text(
        "name: shop\n" + "config-version: 1\n", encoding="utf-8"
    )
    (root / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + "shop.duckdb" + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )
    models = root / "models"
    models.mkdir()
    (models / "orders.yml").write_text(MODEL_TEXT, encoding="utf-8")


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capfd, caplog):
    project = tmp_path / "proj"
    project.mkdir()
    _make_project(project)
    monkeypatch.chdir(project)

    rc = compile_task.main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )

    captured = capfd.readouterr()
    output = captured.out + "\n" + captured.err + "\n" + caplog.text

    assert rc == 1, output

    manifest_path = project / "target" / "manifest.json"
    assert not manifest_path.exists(), "a manifest was written despite the compile error"

    assert "missing_entity" in output, output
    assert "orders.yml" in output, output

    lines_reported = set()
    for match in re.finditer(r"orders\.yml:(\d+)", output):
        lines_reported.add(int(match.group(1)))
    assert lines_reported & {REFERENCES_LINE, COLUMN_LINE}, (
        "error does not name the line of the offending reference; got lines "
        + repr(sorted(lines_reported))
        + " in output:\n"
        + output
    )

    # The diagnostic mentioning missing_entity should be on the same line as the file reference.
    matching = [
        line for line in output.splitlines()
        if "missing_entity" in line and "orders.yml" in line
    ]
    assert matching, output