# hotdocs-criterion: sha256:0a9e2cd8346ecbeadf805b7567ae5f35b289f000fa037c49c36e33679c0a2f4c
"""AC-DTASK-025: plan prints the plan's warnings as `Warning: ...` lines.

Covers R-DTASK-014.
"""
import os

import pytest

import deploy_task


pytest.importorskip("duckdb")


CUSTOMER_ENTITY = (
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
)

NOTE_ENTITY = (
    "  - name: note\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def make_project(root):
    project_dir = os.path.join(root, "shop")
    os.makedirs(project_dir)
    write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\nconfig-version: 1\n",
    )
    db_path = os.path.join(root, "shop.duckdb")
    write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )
    write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\nentities:\n" + CUSTOMER_ENTITY + NOTE_ENTITY,
    )
    return project_dir


def output_lines(text):
    lines = text.splitlines()
    while lines and lines[-1].strip() == "":
        lines.pop()
    return lines


def test_plan_prints_drop_table_skip_warning_between_header_and_summary(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)

    project_dir = make_project(str(tmp_path))

    # Apply the project once.
    rc = deploy_task.main(["apply", "--project-dir", project_dir])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err

    # A plan of the unchanged project prints no warning line.
    rc = deploy_task.main(["plan", "--project-dir", project_dir])
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err
    unchanged_lines = output_lines(captured.out)
    assert not [l for l in unchanged_lines if l.startswith("Warning: ")], captured.out

    # Remove entity note from the model file.
    write(
        os.path.join(project_dir, "models", "shop.yml"),
        "version: 1\nentities:\n" + CUSTOMER_ENTITY,
    )

    rc = deploy_task.main(
        ["plan", "--project-dir", project_dir, "--select", "customer"]
    )
    captured = capsys.readouterr()
    assert rc == 0, captured.out + captured.err

    lines = output_lines(captured.out)
    warning = "Warning: drop_table changes are skipped when selecting"
    assert warning in lines, captured.out

    header_indexes = [
        i for i, l in enumerate(lines) if l.startswith("-- dmt plan for shop")
    ]
    assert header_indexes, captured.out
    warning_index = lines.index(warning)
    assert warning_index > header_indexes[0], captured.out
    assert warning_index < len(lines) - 1, captured.out