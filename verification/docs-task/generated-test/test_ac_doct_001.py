# hotdocs-criterion: sha256:8d873db24f0042f8743ef2e8d1913a778b616779d76c3760678b6ca92a70f962
import os

import pytest

import docs_task


def _write_project(root):
    project = root / "shop"
    project.mkdir()
    (project / "dmt_project.yml").write_text("name: shop\nconfig-version: 1\n")
    db_path = str(root / "dev.duckdb")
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
    (models / "customer.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: email\n"
        "        type: varchar(200)\n"
    )
    return project


@pytest.fixture
def project_dir(tmp_path, monkeypatch):
    project = _write_project(tmp_path)
    monkeypatch.setenv("DMT_PROFILES_DIR", str(project))
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(project)
    return str(project)


def _argv_cases(d):
    return [
        [],
        ["erd"],
        ["docs"],
        ["erd", "export", "--project-dir", d],
        ["erd", "export", "--project-dir", d, "--format", "mermaid", "-s", "colour:red"],
        ["docs", "publish"],
        ["erd", "export", "--project-dir", d, "--format", "png"],
        ["docs", "serve", "--project-dir", d, "--port", "x"],
        ["docs", "generate", "--project-dir", d, "--with-pl"],
        ["docs", "serve", "--project-dir", d, "--po", "1"],
        ["erd", "export", "--project-dir", d, "--form", "dot"],
        ["erd", "export", "--project-dir", d, "--format"],
    ]


def test_unknown_target_returns_3_and_names_it(project_dir, capsys):
    rc = docs_task.main(
        ["docs", "generate", "--project-dir", project_dir, "--target", "nope"]
    )
    captured = capsys.readouterr()
    assert rc == 3
    assert "nope" in captured.err


@pytest.mark.parametrize("index", list(range(12)))
def test_usage_and_config_errors_return_3(project_dir, capsys, index):
    argv = _argv_cases(project_dir)[index]
    rc = docs_task.main(list(argv))
    capsys.readouterr()
    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc)