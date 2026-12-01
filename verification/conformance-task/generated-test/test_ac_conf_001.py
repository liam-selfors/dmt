# hotdocs-criterion: sha256:d623e188ab8b88e84c03af935ebf3ea8d9288edddee22c724c713d6920d270a0
import os

import pytest

import conformance_task


def _make_project(root):
    project_dir = os.path.join(str(root), "shop")
    os.makedirs(project_dir)
    with open(os.path.join(project_dir, "dmt_project.yml"), "w") as fh:
        fh.write("name: shop\n" + "config-version: 1\n")
    db_path = os.path.join(str(root), "shop.duckdb")
    profiles = (
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      schema: main\n"
        + "      path: " + repr(db_path) + "\n"
    )
    with open(os.path.join(project_dir, "profiles.yml"), "w") as fh:
        fh.write(profiles)
    return project_dir


CASES = [
    ("keep_with_value", lambda d: ["conformance", "--project-dir", d, "--keep=x"]),
    ("unknown_flag", lambda d: ["conformance", "--bogus"]),
    ("abbreviated_flag", lambda d: ["conformance", "--project-dir", d, "--kee"]),
    ("missing_verb_with_flags", lambda d: ["--project-dir", d]),
    ("other_verb", lambda d: ["plan", "--project-dir", d]),
    ("empty_argv", lambda d: []),
]


@pytest.mark.parametrize("label,make_argv", CASES, ids=[c[0] for c in CASES])
def test_usage_errors_return_3_and_print_usage(tmp_path, monkeypatch, capsys, label, make_argv):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project_dir = _make_project(tmp_path)
    monkeypatch.chdir(str(tmp_path))
    argv = make_argv(project_dir)

    rc = conformance_task.main(list(argv))
    captured = capsys.readouterr()

    assert rc == 3, "argv " + repr(argv) + " returned " + repr(rc)
    assert captured.err.strip() != "", "argv " + repr(argv) + " printed nothing to stderr"
    assert "usage" in captured.err.lower(), (
        "argv " + repr(argv) + " stderr has no usage message: " + repr(captured.err)
    )