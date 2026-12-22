# hotdocs-criterion: sha256:bc3fbbfeea53b013520c56394fcf5ea88de42be7927a4e08ce32c2c82f14c3d4
import os

import pytest

import export_task


def write_project(root):
    project = root / "project"
    (project / "models").mkdir(parents=True)
    (project / "dmt_project.yml").write_text(
        "name: shop\n"
        "config-version: 1\n"
    )
    (project / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: dev.duckdb\n"
        "      schema: main\n"
    )
    (project / "models" / "shop.yml").write_text(
        "version: 1\n"
        "entities:\n"
        "  - name: product\n"
        "    columns:\n"
        "      - name: product_id\n"
        "        type: bigint\n"
        "        primary_key: true\n"
        "      - name: slug\n"
        "        type: string(80)\n"
        "        nullable: false\n"
        "        unique: true\n"
        "api:\n"
        "  resources:\n"
        "    - entity: ref('product')\n"
        "      path: /products\n"
        "      access: public\n"
        "      operations:\n"
        "        list: {}\n"
    )
    return project


def snapshot(root):
    result = {}
    for dirpath, dirnames, filenames in os.walk(str(root)):
        rel_dir = os.path.relpath(dirpath, str(root))
        result[("dir", rel_dir)] = None
        for name in filenames:
            full = os.path.join(dirpath, name)
            with open(full, "rb") as handle:
                result[("file", os.path.join(rel_dir, name))] = handle.read()
    return result


def collapse(text):
    return " ".join(text.split())


EXPORT_HELPS = [
    "Directory of the generated package, relative to the project directory; its name is the package's name",
    "Replace files that dmt did not generate",
    "Write nothing; exit 1 with a diff when any file under DIR differs from what dmt would write",
]

COMMON_HELPS = [
    "Directory holding dmt_project.yml (default: the current directory)",
    "Directory holding profiles.yml (default: DMT_PROFILES_DIR, the project directory, ~/.dmt, then ~/.dbt)",
    "Target of the profile to use (default: DMT_TARGET, then the profile's target)",
    "Project variables as a YAML mapping, e.g. '{region: eu}'",
    "Log output format: text or json",
    "Lowest log level shown: debug, info, warn or error (default: info)",
]


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("COLUMNS", "200")
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    proj = write_project(tmp_path)
    monkeypatch.chdir(str(tmp_path))
    return tmp_path, proj


def common(proj):
    return ["--project-dir", str(proj), "--profiles-dir", str(proj)]


def run_refused(capsys, root, argv, expected_in_stderr):
    before = snapshot(root)
    capsys.readouterr()
    code = export_task.main(argv)
    captured = capsys.readouterr()
    after = snapshot(root)
    assert code == 3, (argv, code, captured.err)
    assert expected_in_stderr in captured.err, (argv, captured.err)
    assert before == after, argv


def test_missing_out_returns_3_with_usage(project, capsys):
    root, proj = project
    run_refused(capsys, root, ["export", "fastapi"] + common(proj), "usage")


def test_unknown_flag_returns_3_with_usage(project, capsys):
    root, proj = project
    argv = ["export", "fastapi"] + common(proj) + ["--out", "api", "--no-such-flag"]
    run_refused(capsys, root, argv, "usage")


def test_missing_subcommand_returns_3_with_usage(project, capsys):
    root, proj = project
    run_refused(capsys, root, ["export"], "usage")


def test_unknown_subcommand_returns_3_with_usage(project, capsys):
    root, proj = project
    argv = ["export", "flask"] + common(proj) + ["--out", "api"]
    run_refused(capsys, root, argv, "usage")


def test_out_not_identifier_returns_3_naming_it(project, capsys):
    root, proj = project
    argv = ["export", "fastapi"] + common(proj) + ["--out", "my-api"]
    run_refused(capsys, root, argv, "my-api")


def test_out_keyword_returns_3_naming_it(project, capsys):
    root, proj = project
    argv = ["export", "fastapi"] + common(proj) + ["--out", "class"]
    run_refused(capsys, root, argv, "class")


def test_help_returns_0_with_every_help_text(project, capsys):
    root, proj = project
    capsys.readouterr()
    code = export_task.main(["export", "fastapi", "-h"] + common(proj))
    captured = capsys.readouterr()
    assert code == 0, captured.err
    out = collapse(captured.out)
    for text in EXPORT_HELPS + COMMON_HELPS:
        assert collapse(text) in out, text