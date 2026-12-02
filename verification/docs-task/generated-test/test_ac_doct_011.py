# hotdocs-criterion: sha256:5e95e4b8be05889b9480d02fd47389ae91cd6b6a06b5bd41ae5f8973f140f173
import difflib
import os

import pytest

import docs_task


PROJECT_YML = "name: shop\nconfig-version: 1\n"

PROFILES_YML = (
    "shop:\n"
    "  target: dev\n"
    "  outputs:\n"
    "    dev:\n"
    "      type: duckdb\n"
    "      schema: main\n"
    "      path: ':memory:'\n"
)

CUSTOMER_BASE = (
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
)

CUSTOMER_WITH_NOTE = CUSTOMER_BASE + (
    "      - name: note\n"
    "        type: string\n"
    "        nullable: true\n"
)

REST = (
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        references: ref('customer')\n"
    "  - name: line\n"
    "    columns:\n"
    "      - name: line_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        references: ref('orders')\n"
)


def model_text(with_note):
    return "version: 1\nentities:\n" + (CUSTOMER_WITH_NOTE if with_note else CUSTOMER_BASE) + REST


def make_project(root):
    os.makedirs(os.path.join(root, "models"))
    with open(os.path.join(root, "dmt_project.yml"), "w", encoding="utf-8") as f:
        f.write(PROJECT_YML)
    with open(os.path.join(root, "profiles.yml"), "w", encoding="utf-8") as f:
        f.write(PROFILES_YML)
    write_model(root, False)
    return root


def write_model(root, with_note):
    with open(os.path.join(root, "models", "shop.yml"), "w", encoding="utf-8") as f:
        f.write(model_text(with_note))


def export_argv(d, out=None, check=False):
    argv = ["erd", "export", "--project-dir", d, "--format", "mermaid"]
    if out is not None:
        argv += ["--out", out]
    if check:
        argv.append("--check")
    return argv


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def test_check_up_to_date_and_stale(tmp_path, capsys):
    d = make_project(str(tmp_path / "proj"))
    out = os.path.join(d, "erd.mmd")

    assert docs_task.main(export_argv(d, out)) == 0
    assert os.path.isfile(out)
    capsys.readouterr()

    before_mtime = os.stat(out).st_mtime_ns
    before_content = read_bytes(out)

    rc = docs_task.main(export_argv(d, out, check=True))
    captured = capsys.readouterr()
    assert rc == 0
    assert out + " is up to date" in captured.out
    assert os.stat(out).st_mtime_ns == before_mtime
    assert read_bytes(out) == before_content

    # Add a nullable string column "note" to customer.
    write_model(d, True)

    rc = docs_task.main(export_argv(d, out, check=True))
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.out.startswith("--- " + out + "\n+++ " + out + " (expected)\n")
    assert "+    string note" in captured.out.splitlines()
    assert out + " is out of date: run dmt erd export without --check" in captured.err
    assert read_bytes(out) == before_content
    assert os.stat(out).st_mtime_ns == before_mtime

    # The diff is exactly difflib's over the rendering dmt would write.
    other = str(tmp_path / "expected.mmd")
    assert docs_task.main(export_argv(d, other)) == 0
    capsys.readouterr()
    with open(other, encoding="utf-8") as f:
        rendered = f.read()
    expected_diff = "".join(
        difflib.unified_diff(
            before_content.decode("utf-8").splitlines(keepends=True),
            rendered.splitlines(keepends=True),
            fromfile=out,
            tofile=out + " (expected)",
        )
    )
    rc = docs_task.main(export_argv(d, out, check=True))
    captured = capsys.readouterr()
    assert rc == 1
    assert captured.out.startswith(expected_diff)
    assert read_bytes(out) == before_content


def test_check_missing_file(tmp_path, capsys):
    d = make_project(str(tmp_path / "proj"))
    out = os.path.join(d, "erd.mmd")
    assert not os.path.exists(out)

    rc = docs_task.main(export_argv(d, out, check=True))
    capsys.readouterr()
    assert rc == 1
    assert not os.path.exists(out)


def test_check_without_out(tmp_path, capsys):
    d = make_project(str(tmp_path / "proj"))

    rc = docs_task.main(export_argv(d, None, check=True))
    captured = capsys.readouterr()
    assert rc == 3
    assert "--check needs --out" in captured.err