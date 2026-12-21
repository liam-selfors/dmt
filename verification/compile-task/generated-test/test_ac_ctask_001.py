# hotdocs-criterion: sha256:6931feb3c075d8e45ee57e488c78ea38044b00e2fad0fe13eb9e4bbec7014f7b
"""AC-CTASK-001: argv parsing of compile_task.main (R-CTASK-001)."""

import compile_task


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_project(root):
    proj = root / "shop"
    proj.mkdir()
    _write(proj / "dmt_project.yml", "name: shop\nconfig-version: 1\n")
    _write(
        proj / "profiles.yml",
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      schema: main\n"
        "      path: dev.duckdb\n",
    )
    _write(
        proj / "models" / "orders.yml",
        "version: 1\n"
        "entities:\n"
        "  - name: orders\n"
        "    description: Customer orders\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "      - name: amount\n"
        "        type: decimal(10,2)\n"
        "    primary_key: [id]\n",
    )
    return str(proj)


def _run(capsys, argv):
    capsys.readouterr()
    rc = compile_task.main(list(argv))
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def _isolate(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)


def test_compile_flag_forms_errors_and_help(tmp_path, monkeypatch, capsys):
    _isolate(monkeypatch, tmp_path)
    d = _make_project(tmp_path)

    rc, out, err = _run(capsys, ["compile", "--project-dir", d])
    assert rc == 0, (out, err)

    rc, out, err = _run(capsys, ["compile", "--project-dir=" + d])
    assert rc == 0, (out, err)

    usage_errors = [
        ["compile", "--project-dir"],
        ["compile", "--bogus"],
        ["frobnicate"],
        [],
        ["compile", "--vars", "[1"],
    ]
    for argv in usage_errors:
        rc, out, err = _run(capsys, argv)
        assert rc == 3, (argv, rc, out, err)
        assert err.strip() != "", argv

    rc, out, err = _run(capsys, ["compile", "-h"])
    assert rc == 0, (out, err)
    assert "usage" in out.lower()


def test_abbreviations_and_foreign_flags_are_usage_errors(tmp_path, monkeypatch, capsys):
    _isolate(monkeypatch, tmp_path)
    d = _make_project(tmp_path)

    cases = [["--he"]]
    for verb in ["parse", "compile", "ls", "lint", "deps", "clean", "schema"]:
        cases.append([verb, "--he"])
    cases.append(["ls", "--project-dir", d, "--outp", "id"])
    cases.append(["lint", "--project-dir", d, "--state", d])

    for argv in cases:
        rc, out, err = _run(capsys, argv)
        assert rc == 3, (argv, rc, out, err)
        assert err.strip() != "", argv