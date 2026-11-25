# hotdocs-criterion: sha256:8e324c3ac758a41eaca59d7b99cd57b8e0e117ed3dbf0e3e353aa1b750487087
import os

import pytest

import compile_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: bigint\n"
    "        primary_key: true\n"
    "      - name: full_label\n"
    "        type: string\n"
)

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: dev.duckdb\n"
)


def _make_project(base):
    proj = base / "shop"
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text(PROJECT_YML)
    (proj / "models" / "customer.yml").write_text(MODEL_YML)
    (proj / "profiles.yml").write_text(PROFILES_YML)
    return proj


@pytest.fixture
def project(tmp_path, monkeypatch):
    for name in ("DMT_PROFILES_DIR", "DMT_TARGET"):
        monkeypatch.delenv(name, raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    proj = _make_project(tmp_path)
    monkeypatch.chdir(proj)
    return proj


def test_ac_ctask_001_argument_parsing(project, capsys):
    d = str(project)

    capsys.readouterr()
    rc = compile_task.main(["compile", "--project-dir", d])
    out = capsys.readouterr()
    assert rc == 0, out.err

    rc = compile_task.main(["compile", "--project-dir=" + d])
    out = capsys.readouterr()
    assert rc == 0, out.err

    usage_errors = [
        ["compile", "--project-dir"],
        ["compile", "--bogus"],
        ["frobnicate"],
        [],
        ["compile", "--vars", "[1"],
    ]
    for argv in usage_errors:
        rc = compile_task.main(list(argv))
        out = capsys.readouterr()
        assert rc == 3, (argv, rc, out.err)
        assert out.err.strip() != "", argv

    rc = compile_task.main(["compile", "-h"])
    out = capsys.readouterr()
    assert rc == 0
    assert "usage" in (out.out + out.err).lower()