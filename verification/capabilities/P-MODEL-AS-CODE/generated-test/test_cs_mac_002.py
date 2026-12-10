# hotdocs-criterion: sha256:3ea525c5ee5f7dc6092199f8359132108901ee00810de139756ef198b5f7933d
import logging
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

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('missing_entity')\"\n"
)


def _run_main(argv):
    try:
        return compile_task.main(argv)
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        if isinstance(code, int):
            return code
        return 1


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capsys, caplog):
    project = tmp_path / "proj"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(PROFILES_YML)
    model_file = project / "models" / "orders.yml"
    model_file.write_text(MODEL_YML)

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.chdir(project)

    caplog.set_level(logging.DEBUG)

    code = _run_main(
        ["compile", "--project-dir", str(project), "--profiles-dir", str(project)]
    )

    captured = capsys.readouterr()
    output = captured.out + "\n" + captured.err + "\n" + caplog.text

    assert code == 1, "expected exit code 1, got " + repr(code) + "; output: " + output

    assert not (project / "target" / "manifest.json").exists()
    assert not list(project.rglob("manifest.json")), "a manifest was written"

    assert "missing_entity" in output, output
    assert "orders.yml" in output, output

    n_lines = len(MODEL_YML.splitlines())
    lines_found = [int(m) for m in re.findall(r"orders\.yml:(\d+)", output)]
    assert lines_found, "error does not name the model file with its line: " + output
    assert any(1 <= n <= n_lines for n in lines_found), (
        "line number not within the model file: " + repr(lines_found)
    )

    # The error line naming the file and line also names missing_entity.
    matching = [
        ln for ln in output.splitlines()
        if re.search(r"orders\.yml:\d+", ln) and "missing_entity" in ln
    ]
    assert matching, "no single error line names file, line and missing_entity: " + output