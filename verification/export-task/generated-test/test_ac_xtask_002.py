# hotdocs-criterion: sha256:317680da2de623ab98ba1c4baa1bdd46bf3835987e711bcbcbe7a2bff36cec96
import importlib
import os
import re
import sys
import time

import pytest

import export_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MISSPELT_LINE_TEXT = "      columns: [product_id, slgu]"


def model_text(entity="product", extra_column=False, misspelt=False, api=True):
    lines = [
        "version: 1",
        "entities:",
        "  - name: " + entity,
        "    columns:",
        "      - name: product_id",
        "        type: bigint",
        "        primary_key: true",
        "      - name: slug",
        "        type: string(80)",
        "        nullable: false",
        "        unique: true",
    ]
    if extra_column:
        lines += [
            "      - name: name",
            "        type: string(20)",
        ]
    if api:
        lines += [
            "api:",
            "  resources:",
            "    - entity: ref(" + repr(entity) + ")",
            "      path: /products",
            "      access: public",
        ]
        if misspelt:
            lines.append(MISSPELT_LINE_TEXT)
        lines += [
            "      operations:",
            "        list: {}",
        ]
    return "\n".join(lines) + "\n"


def write_project(root, quoting=None, entity="product"):
    root = str(root)
    project_yml = "name: shop\nconfig-version: 1\n"
    if quoting is not None:
        project_yml += "quoting:\n  identifier: " + ("true" if quoting else "false") + "\n"
    with open(os.path.join(root, "dmt_project.yml"), "w", encoding="utf-8") as fh:
        fh.write(project_yml)
    profiles = (
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: dev.duckdb\n"
        "      schema: main\n"
    )
    with open(os.path.join(root, "profiles.yml"), "w", encoding="utf-8") as fh:
        fh.write(profiles)
    os.makedirs(os.path.join(root, "models"), exist_ok=True)
    write_model(root, model_text(entity=entity))


def write_model(root, text):
    with open(os.path.join(str(root), "models", "shop.yml"), "w", encoding="utf-8") as fh:
        fh.write(text)


def run(root, capsys):
    root = str(root)
    capsys.readouterr()
    rc = export_task.main(
        ["export", "fastapi", "--project-dir", root, "--profiles-dir", root, "--out", "shop_api"]
    )
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def snapshot(out_dir):
    result = {}
    for dirpath, dirnames, filenames in os.walk(out_dir):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, out_dir)
            st = os.stat(full)
            with open(full, "rb") as fh:
                data = fh.read()
            result[rel] = (st.st_mtime_ns, data)
    return result


def printed(stdout, rel):
    candidates = {rel, rel.replace(os.sep, "/")}
    for line in stdout.splitlines():
        s = line.strip()
        if any(s.endswith(c) for c in candidates):
            return True
    return False


def test_export_sequence(tmp_path, capsys):
    root = tmp_path
    write_project(root)
    out_dir = os.path.join(str(root), "shop_api")

    # 1: first export
    rc1, out1, err1 = run(root, capsys)
    assert rc1 == 0, out1 + err1
    assert os.path.isdir(out_dir)
    snap1 = snapshot(out_dir)
    assert len(snap1) == 7, sorted(snap1)
    for rel in snap1:
        assert printed(out1, rel), (rel, out1)

    # 2: again, nothing changes
    time.sleep(1.1)
    rc2, out2, err2 = run(root, capsys)
    assert rc2 == 0, out2 + err2
    assert "the API package is up to date" in out2
    snap2 = snapshot(out_dir)
    assert snap2 == snap1

    # 3: add a column name string(20)
    time.sleep(1.1)
    write_model(root, model_text(extra_column=True))
    rc3, out3, err3 = run(root, capsys)
    assert rc3 == 0, out3 + err3
    assert "models.py" in out3
    assert "tables.py" in out3
    assert "runtime.py" not in out3
    snap3 = snapshot(out_dir)

    # 4: misspelt column in the api section
    time.sleep(1.1)
    text4 = model_text(extra_column=True, misspelt=True)
    write_model(root, text4)
    misspelt_line = text4.split("\n").index(MISSPELT_LINE_TEXT) + 1
    rc4, out4, err4 = run(root, capsys)
    assert rc4 == 1, out4 + err4
    combined4 = out4 + "\n" + err4
    e402_lines = [l for l in combined4.splitlines() if "E402" in l]
    assert e402_lines, combined4
    assert any((":" + str(misspelt_line) + ":") in l for l in e402_lines), (misspelt_line, e402_lines)
    assert snapshot(out_dir) == snap3

    # 5: api section removed
    write_model(root, model_text(extra_column=True, api=False))
    rc5, out5, err5 = run(root, capsys)
    assert rc5 == 3, out5 + err5
    assert "the project has no api section" in (out5 + "\n" + err5)
    assert snapshot(out_dir) == snap3


def _purge_shop_api():
    for key in list(sys.modules):
        if key == "shop_api" or key.startswith("shop_api."):
            del sys.modules[key]


@pytest.mark.parametrize("quoting,expected", [(True, "Product"), (None, "product")])
def test_quoting_controls_table_name(tmp_path, capsys, quoting, expected):
    root = tmp_path
    write_project(root, quoting=quoting, entity="Product")
    rc, out, err = run(root, capsys)
    assert rc == 0, out + err
    assert os.path.isfile(os.path.join(str(root), "shop_api", "tables.py"))

    _purge_shop_api()
    sys.path.insert(0, str(root))
    importlib.invalidate_caches()
    try:
        tables = importlib.import_module("shop_api.tables")
        table = tables.TABLES["Product"]
        assert field(table, "name") == expected
    finally:
        try:
            sys.path.remove(str(root))
        except ValueError:
            pass
        _purge_shop_api()