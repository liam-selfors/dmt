# hotdocs-criterion: sha256:1a82aec5b459c313cd5d3fcd2ad713761a3ebd5b74aef724ea41126efa18225a
import os
import re

import compile_task


MODEL_TEXT = (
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


def _line_number(text, needle):
    for i, line in enumerate(text.splitlines(), start=1):
        if needle in line:
            return i
    raise AssertionError("needle not found: " + needle)


def _write_project(project_dir):
    os.makedirs(os.path.join(project_dir, "models"), exist_ok=True)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\n" "config-version: 1\n")
    duckdb_path = os.path.join(project_dir, "shop.duckdb")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(duckdb_path) + "\n"
            "      schema: main\n"
        )
    with open(os.path.join(project_dir, "models", "orders.yml"), "w") as f:
        f.write(MODEL_TEXT)


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capfd):
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    project_dir = str(tmp_path / "shop")
    _write_project(project_dir)
    monkeypatch.chdir(project_dir)

    code = compile_task.main(
        ["compile", "--project-dir", project_dir, "--profiles-dir", project_dir]
    )
    out, err = capfd.readouterr()
    text = out + err

    assert code == 1, text

    assert not os.path.exists(os.path.join(project_dir, "target", "manifest.json")), text

    assert "missing_entity" in text, text
    assert "orders.yml" in text, text

    ref_line = _line_number(MODEL_TEXT, "references:")
    col_line = _line_number(MODEL_TEXT, "- name: customer_id")
    accepted = {ref_line, col_line}

    found = False
    for line in text.splitlines():
        if "missing_entity" not in line:
            continue
        m = re.search(r"orders\.yml:(\d+)", line)
        if m and int(m.group(1)) in accepted:
            found = True
            break
    assert found, (
        "expected an error line naming orders.yml, its line ("
        + repr(sorted(accepted))
        + ") and missing_entity; got:\n"
        + text
    )