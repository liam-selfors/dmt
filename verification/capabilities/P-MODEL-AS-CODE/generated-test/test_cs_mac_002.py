# hotdocs-criterion: sha256:7c9adb6b4ffa0df0265197c4b9e4070c3e0a8723cc18d249bfb5009dcab5c95d
"""CS-MAC-002: an unresolved ref('missing_entity') makes "dmt compile" exit 1,
write no manifest, and report the model file, its line and "missing_entity"."""

import logging
import os
import re

import compile_task


ORDERS_YML = (
    "version: 1\n"                                  # 1
    "entities:\n"                                   # 2
    "  - name: orders\n"                            # 3
    "    columns:\n"                                # 4
    "      - name: id\n"                            # 5
    "        type: bigint\n"                        # 6
    "        primary_key: true\n"                   # 7
    "      - name: customer_id\n"                   # 8
    "        type: bigint\n"                        # 9
    "        references: \"ref('missing_entity')\"\n"  # 10
)

# The reference value sits on line 10; its column item starts on line 8.
ACCEPTABLE_LINES = {8, 10}


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(root):
    project = root / "shop"
    _write(project / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        project / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: shop.duckdb\n"
        "      schema: main\n",
    )
    _write(project / "models" / "orders.yml", ORDERS_YML)
    return project


def test_compile_unresolved_ref_fails_without_manifest(tmp_path, monkeypatch, capfd, caplog):
    project = _make_project(tmp_path)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project)

    caplog.set_level(logging.DEBUG)
    rc = compile_task.main(
        [
            "compile",
            "--project-dir",
            str(project),
            "--profiles-dir",
            str(project),
        ]
    )
    captured = capfd.readouterr()
    output = captured.out + "\n" + captured.err + "\n" + caplog.text

    # Exits 1 (a compile error, not a usage/config error).
    assert rc == 1, "expected exit code 1, got " + repr(rc) + "; output:\n" + output

    # Writes no manifest.
    assert not os.path.exists(str(project / "target" / "manifest.json")), output

    # The error names "missing_entity".
    assert "missing_entity" in output, output

    # The error names the model file and its line.
    assert "orders.yml" in output, output
    lines_found = {
        int(m.group(1)) for m in re.finditer(r"orders\.yml:(\d+)", output)
    }
    assert lines_found & ACCEPTABLE_LINES, (
        "expected the error to give orders.yml with line 8 or 10, found "
        + repr(sorted(lines_found))
        + "; output:\n"
        + output
    )