# hotdocs-criterion: sha256:5fa9be5d1cb298e3cdf917b8422dd8e697107c671e73205f3913baca99bbb292
import os
import re

import compile_task


MODEL_TEXT = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        references: \"ref('missing_entity')\"\n"
)

# Line 13 is where the offending column item starts, line 15 is the
# `references` value itself.
REFERENCES_LINE = 15
COLUMN_LINE = 13


def _write_project(project_dir):
    os.makedirs(os.path.join(project_dir, "models"))
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as f:
        f.write("name: shop\nconfig-version: 1\n")
    with open(os.path.join(project_dir, "profiles.yml"), "w") as f:
        f.write(
            "shop:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            "      path: " + repr(os.path.join(project_dir, "shop.duckdb")) + "\n"
            "      schema: main\n"
        )
    with open(os.path.join(project_dir, "models", "orders.yml"), "w") as f:
        f.write(MODEL_TEXT)


def _run(argv):
    try:
        return compile_task.main(argv)
    except SystemExit as exc:
        code = exc.code
        if code is None:
            return 0
        return code if isinstance(code, int) else 1


def test_cs_mac_002_unresolved_ref_fails_compile(tmp_path, monkeypatch, capfd, caplog):
    project_dir = str(tmp_path / "shop")
    os.makedirs(project_dir)
    _write_project(project_dir)
    monkeypatch.chdir(project_dir)

    manifest_path = os.path.join(project_dir, "target", "manifest.json")
    assert not os.path.exists(manifest_path)

    code = _run([
        "compile",
        "--project-dir", project_dir,
        "--profiles-dir", project_dir,
        "--target", "dev",
    ])

    assert code == 1

    assert not os.path.exists(manifest_path)

    captured = capfd.readouterr()
    output = captured.out + "\n" + captured.err + "\n" + caplog.text

    assert "missing_entity" in output

    matches = re.findall(r"orders\.yml:(\d+)", output)
    assert matches, "error output does not name the model file with a line: " + repr(output)
    lines = {int(m) for m in matches}
    assert lines & {REFERENCES_LINE, COLUMN_LINE}, (
        "error names the file but not the line of the reference: " + repr(output)
    )

    # The line naming the file and line also names the missing entity.
    error_lines = [
        ln for ln in output.splitlines()
        if re.search(r"orders\.yml:(\d+)", ln) and "missing_entity" in ln
    ]
    assert error_lines, repr(output)