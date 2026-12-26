# hotdocs-criterion: sha256:f6cb1679dff94e5408a4a1b5077219c144ee75b14e1c6e74379fc69146eb25fb
import os

import interop_task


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

MODEL_YML = (
    "version: 1\n"
    "entities:\n"
    "  - name: customer\n"
    "    columns:\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "  - name: orders\n"
    "    columns:\n"
    "      - name: order_id\n"
    "        type: integer\n"
    "        primary_key: true\n"
    "      - name: customer_id\n"
    "        type: integer\n"
    "        references: \"ref('customer')\"\n"
)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _make_project(root):
    project = os.path.join(str(root), "shop")
    os.makedirs(project)
    _write(os.path.join(project, "dmt_project.yml"), PROJECT_YML)
    _write(os.path.join(project, "profiles.yml"), PROFILES_YML)
    _write(os.path.join(project, "models", "shop.yml"), MODEL_YML)
    return project


def _snapshot(directory):
    result = {}
    for base, _dirs, files in os.walk(directory):
        for name in files:
            full = os.path.join(base, name)
            with open(full, "rb") as fh:
                result[os.path.relpath(full, directory)] = fh.read()
    return result


def test_ac_itask_004_dbt_export_writes_refuses_then_overwrites(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)
    project = _make_project(tmp_path)
    monkeypatch.chdir(project)

    # First run: writes sources/<schema>.yml and prints its relative path.
    capsys.readouterr()
    rc1 = interop_task.main(["dbt", "export", "--project-dir", project, "--out", "dbt"])
    out1 = capsys.readouterr().out
    assert rc1 == 0, out1

    sources_dir = os.path.join(project, "dbt", "sources")
    assert os.path.isdir(sources_dir), "dbt/sources was not written under the current directory"
    source_files = sorted(n for n in os.listdir(sources_dir) if n.endswith(".yml"))
    assert len(source_files) == 1, source_files
    source_name = source_files[0]
    schema = source_name[: -len(".yml")]
    assert schema

    lines = [line.strip() for line in out1.splitlines()]
    expected_line = os.path.join("dbt", "sources", source_name)
    assert expected_line == "dbt/sources/" + source_name or os.sep != "/"
    assert expected_line in lines, out1

    before = _snapshot(os.path.join(project, "dbt"))

    # Second run: files exist, no --overwrite -> refuse with 1, nothing written.
    rc2 = interop_task.main(["dbt", "export", "--project-dir", project, "--out", "dbt"])
    capsys.readouterr()
    assert rc2 == 1
    assert _snapshot(os.path.join(project, "dbt")) == before

    # Third run: --overwrite --contracts -> 0 and the staging model is written.
    rc3 = interop_task.main(
        ["dbt", "export", "--project-dir", project, "--out", "dbt", "--overwrite", "--contracts"]
    )
    out3 = capsys.readouterr().out
    assert rc3 == 0, out3
    stg_orders = os.path.join(project, "dbt", "models", schema, "stg_orders.sql")
    assert os.path.isfile(stg_orders), out3
    assert os.path.isfile(os.path.join(sources_dir, source_name))