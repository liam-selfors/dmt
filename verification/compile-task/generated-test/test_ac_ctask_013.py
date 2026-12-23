# hotdocs-criterion: sha256:20555baaeef4cd63ad1770e3ac306441f1a38182f59764a02213579191034f8e
"""AC-CTASK-013: E303 for names equal in the dialect's first max_identifier_length characters."""

import argparse
import os

import pytest

import compile_task


P = "x" * 63
NAME_A = P + "a"
NAME_B = P + "b"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _profiles(adapter):
    if adapter == "postgres":
        out = (
            "      type: postgres\n"
            "      schema: public\n"
            "      host: localhost\n"
            "      port: 5432\n"
            "      user: dmt\n"
            "      password: secret\n"
            "      dbname: db\n"
        )
    else:
        out = (
            "      type: duckdb\n"
            "      schema: main\n"
            "      path: dev.duckdb\n"
        )
    return (
        "proj:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n" + out
    )


def _models_a():
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: t\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "    indexes:\n"
        "      - name: " + NAME_A + "\n"
        "        columns: [id]\n"
        "      - name: " + NAME_B + "\n"
        "        columns: [id]\n"
    )


def _models_b():
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: t\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "    unique_keys:\n"
        "      - name: " + NAME_A + "\n"
        "        columns: [id]\n"
        "  - name: u\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "    indexes:\n"
        "      - name: " + NAME_B + "\n"
        "        columns: [id]\n"
    )


def _models_c():
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: t\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "    checks:\n"
        "      - name: " + NAME_A + "\n"
        "        expression: \"id > 0\"\n"
        "  - name: u\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "    checks:\n"
        "      - name: " + NAME_B + "\n"
        "        expression: \"id > 0\"\n"
    )


def _models_d():
    return (
        "version: 1\n"
        "entities:\n"
        "  - name: t\n"
        "    columns:\n"
        "      - name: id\n"
        "        type: bigint\n"
        "    indexes:\n"
        "      - name: " + NAME_A + "\n"
        "        columns: [id]\n"
    )


PROJECTS = {
    "A": ("postgres", _models_a),
    "B": ("postgres", _models_b),
    "C": ("postgres", _models_c),
    "D": ("postgres", _models_d),
    "E": ("duckdb", _models_a),
}


def _compile(tmp_path, monkeypatch, key):
    for var in ("DMT_PROFILES_DIR", "DMT_TARGET"):
        monkeypatch.delenv(var, raising=False)
    adapter, models = PROJECTS[key]
    proj = tmp_path / ("proj_" + key)
    (proj / "models").mkdir(parents=True)
    (proj / "dmt_project.yml").write_text("name: proj\nconfig-version: 1\n")
    (proj / "profiles.yml").write_text(_profiles(adapter))
    (proj / "models" / "models.yml").write_text(models())

    parser = argparse.ArgumentParser()
    compile_task.add_common_arguments(parser)
    args = parser.parse_args(
        ["--project-dir", str(proj), "--profiles-dir", str(proj), "--target", "dev"]
    )
    for name, default in (("select", None), ("exclude", None), ("state", None)):
        if not hasattr(args, name):
            setattr(args, name, default)

    monkeypatch.chdir(proj)
    ctx = compile_task.build_context(args)
    return compile_task.compile_context(ctx)


def _e303(outcome):
    return [d for d in field(outcome, "diagnostics") if field(d, "code") == "E303"]


@pytest.mark.parametrize("key", ["A", "B"])
def test_conflicting_long_names_report_one_e303(tmp_path, monkeypatch, key):
    outcome = _compile(tmp_path, monkeypatch, key)
    assert field(outcome, "ok") is False
    found = _e303(outcome)
    assert len(found) == 1, [str(d) for d in field(outcome, "diagnostics")]
    diag = found[0]
    assert field(diag, "severity") == "error"
    message = field(diag, "message")
    assert NAME_A in message
    assert NAME_B in message
    assert "63" in message
    if key == "B":
        # The unique key (entity t) is named before the index (entity u).
        assert message.index(NAME_A) < message.index(NAME_B)


@pytest.mark.parametrize("key", ["C", "D", "E"])
def test_non_conflicting_long_names_are_ok(tmp_path, monkeypatch, key):
    outcome = _compile(tmp_path, monkeypatch, key)
    diagnostics = field(outcome, "diagnostics")
    assert _e303(outcome) == [], [str(d) for d in diagnostics]
    assert field(outcome, "ok") is True, [str(d) for d in diagnostics]