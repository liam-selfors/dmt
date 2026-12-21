# hotdocs-criterion: sha256:9685643b38c063942cec2cf0b43298575cc95f0ab755865a83d2595f0e8078f0
import os
import time

import pytest

import docs_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      path: dev.duckdb\n"
    "      schema: main\n"
)


def _model_text(with_note=False):
    text = (
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "        primary_key: true\n"
    )
    if with_note:
        text += (
            "      - name: note\n"
            "        type: string\n"
            "        nullable: true\n"
        )
    text += (
        "  - name: orders\n"
        "    columns:\n"
        "      - name: order_id\n"
        "        type: integer\n"
        "        primary_key: true\n"
        "      - name: customer_id\n"
        "        type: integer\n"
        "        nullable: false\n"
        "        references: ref('customer')\n"
        "  - name: line\n"
        "    columns:\n"
        "      - name: line_id\n"
        "        type: integer\n"
        "        primary_key: true\n"
        "      - name: order_id\n"
        "        type: integer\n"
        "        nullable: false\n"
        "        references: ref('orders')\n"
    )
    return text


def _make_project(base):
    d = os.path.join(str(base), "proj")
    os.makedirs(os.path.join(d, "models"))
    with open(os.path.join(d, "dmt_project.yml"), "w", encoding="utf-8") as f:
        f.write(PROJECT_YML)
    with open(os.path.join(d, "profiles.yml"), "w", encoding="utf-8") as f:
        f.write(PROFILES_YML)
    with open(os.path.join(d, "models", "shop.yml"), "w", encoding="utf-8") as f:
        f.write(_model_text())
    return d


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _argv(d, out, check=False):
    argv = ["erd", "export", "--project-dir", d, "--format", "mermaid", "--out", out]
    if check:
        argv.append("--check")
    return argv


def test_check_up_to_date(env, capsys):
    d = _make_project(env)
    out = d + "/erd.mmd"
    assert docs_task.main(_argv(d, out)) == 0
    assert os.path.isfile(out)
    with open(out, "rb") as f:
        before_content = f.read()
    before_mtime = os.stat(out).st_mtime_ns
    capsys.readouterr()
    time.sleep(0.05)

    rc = docs_task.main(_argv(d, out, check=True))
    captured = capsys.readouterr()
    assert rc == 0
    assert out + " is up to date" in captured.out
    assert os.stat(out).st_mtime_ns == before_mtime
    with open(out, "rb") as f:
        assert f.read() == before_content


def test_check_out_of_date(env, capsys):
    d = _make_project(env)
    out = d + "/erd.mmd"
    assert docs_task.main(_argv(d, out)) == 0
    with open(out, "rb") as f:
        before_content = f.read()
    before_mtime = os.stat(out).st_mtime_ns

    with open(os.path.join(d, "models", "shop.yml"), "w", encoding="utf-8") as f:
        f.write(_model_text(with_note=True))
    capsys.readouterr()
    time.sleep(0.05)

    rc = docs_task.main(_argv(d, out, check=True))
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.out.startswith("--- " + out + "\n+++ " + out + " (expected)\n")
    assert "+    string note" in captured.out.splitlines()
    assert out + " is out of date: run dmt erd export without --check" in captured.err
    assert os.stat(out).st_mtime_ns == before_mtime
    with open(out, "rb") as f:
        assert f.read() == before_content


def test_check_missing_file(env, capsys):
    d = _make_project(env)
    out = d + "/erd.mmd"
    assert not os.path.exists(out)
    rc = docs_task.main(_argv(d, out, check=True))
    capsys.readouterr()
    assert rc == 1
    assert not os.path.exists(out)


def test_check_without_out(env, capsys):
    d = _make_project(env)
    rc = docs_task.main(["erd", "export", "--project-dir", d, "--format", "mermaid", "--check"])
    captured = capsys.readouterr()
    assert rc == 3
    assert "--check needs --out" in captured.err