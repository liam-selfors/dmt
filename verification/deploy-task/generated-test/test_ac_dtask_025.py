# hotdocs-criterion: sha256:dc072b3198a02aeab152a5eb1c95a12194722a448f4af32c4cc2815a676b5a1f
import os

import deploy_task


MODEL_WITH_NOTE = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: email\n"
    "        type: string\n"
    "      - name: name\n"
    "        type: string\n"
    "  - name: note\n"
    "    columns:\n"
    "      - name: id\n"
    "        type: bigint\n"
)

MODEL_WITHOUT_NOTE = (
    "version: 1\n"
    "entities:\n"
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

WARNING_TEXT = "Warning: drop_table changes are skipped when selecting"


def _make_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(root / "shop.duckdb")
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n"
    )
    (project / "profiles.yml").write_text(profiles)
    models = project / "models"
    models.mkdir()
    model_file = models / "shop.yml"
    model_file.write_text(MODEL_WITH_NOTE)
    return project, model_file


def _lines(text):
    lines = text.splitlines()
    while lines and not lines[-1].strip():
        lines.pop()
    return lines


def test_ac_dtask_025_drop_table_warning_printed_between_header_and_last_line(
    tmp_path, capsys, monkeypatch
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project, model_file = _make_project(tmp_path)
    monkeypatch.chdir(str(project))
    d = str(project)

    # Apply once.
    rc = deploy_task.main(["apply", "--project-dir", d, "--profiles-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # A plan of the unchanged project prints no warning lines.
    rc = deploy_task.main(["plan", "--project-dir", d, "--profiles-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    for line in out.out.splitlines():
        assert not line.startswith("Warning: "), out.out

    # Remove entity note from the model file.
    model_file.write_text(MODEL_WITHOUT_NOTE)

    rc = deploy_task.main(
        ["plan", "--project-dir", d, "--profiles-dir", d, "--select", "customer"]
    )
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    lines = _lines(out.out)
    assert lines, out.out

    header_idx = next(
        (i for i, l in enumerate(lines) if l.startswith("-- dmt plan for shop")),
        None,
    )
    assert header_idx is not None, out.out

    warn_idx = next(
        (i for i, l in enumerate(lines) if l.startswith(WARNING_TEXT)),
        None,
    )
    assert warn_idx is not None, out.out

    last_idx = len(lines) - 1
    assert header_idx < warn_idx < last_idx, out.out