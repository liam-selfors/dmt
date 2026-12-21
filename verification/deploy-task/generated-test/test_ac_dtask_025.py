# hotdocs-criterion: sha256:6021881469f9c72aba74c9b9ad0348c152d92b4c8b62ee56d411d45d1aacdccb
"""AC-DTASK-025: `dmt plan` prints the plan's warnings as `Warning: <warning>`
lines after the rendered SQL and before the closing line (R-DTASK-014)."""

import os

import pytest

import deploy_task


WARNING_LINE = "Warning: drop_table changes are skipped when selecting"
HEADER_PREFIX = "-- dmt plan for shop"


PROJECT_YML = "name: shop\nconfig-version: 1\n"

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


def _profiles_yml(db_path):
    return (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(str(db_path)) + "\n"
        "      schema: main\n"
    )


def _make_project(tmp_path):
    project = tmp_path / "shop"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(PROJECT_YML)
    (project / "profiles.yml").write_text(_profiles_yml(tmp_path / "shop.duckdb"))
    (project / "models" / "shop.yml").write_text(MODEL_WITH_NOTE)
    return project


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for var in ("DMT_PROFILES_DIR", "DMT_TARGET"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    os.makedirs(str(tmp_path / "home"), exist_ok=True)
    monkeypatch.chdir(tmp_path)


def test_ac_dtask_025_plan_prints_warning_lines(tmp_path, capsys, clean_env):
    project = _make_project(tmp_path)
    d = str(project)

    # Apply the project once.
    rc = deploy_task.main(["apply", "--project-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    # A plan of the unchanged project prints no warning line.
    rc = deploy_task.main(["plan", "--project-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err
    unchanged_lines = out.out.splitlines()
    assert not [l for l in unchanged_lines if l.startswith("Warning: ")], out.out

    # Remove entity note from the model file, then plan selecting customer.
    (project / "models" / "shop.yml").write_text(MODEL_WITHOUT_NOTE)

    rc = deploy_task.main(["plan", "--project-dir", d, "--select", "customer"])
    out = capsys.readouterr()
    assert rc == 0, out.out + out.err

    lines = [l.rstrip() for l in out.out.splitlines()]
    while lines and lines[-1] == "":
        lines.pop()

    assert WARNING_LINE in lines, out.out
    warning_index = lines.index(WARNING_LINE)

    header_indexes = [i for i, l in enumerate(lines) if l.startswith(HEADER_PREFIX)]
    assert header_indexes, out.out
    header_index = header_indexes[0]

    assert header_index < warning_index, out.out
    assert warning_index < len(lines) - 1, out.out