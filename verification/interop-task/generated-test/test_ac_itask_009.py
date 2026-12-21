# hotdocs-criterion: sha256:2a311d7af48fb8d13c4dba08620b899b26b621a6a3dac365b12b7349497ae6a1
"""AC-ITASK-009: `dmt dbt export` returns 1 on a compile failure, reports the
unresolved reference on stderr and writes no dbt directory."""

import os

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _make_project(root):
    project_dir = os.path.join(root, "shop")
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: "
        + repr(os.path.join(root, "dev.duckdb"))
        + "\n"
        + "      schema: main\n",
    )
    _write(
        os.path.join(project_dir, "models", "orders.yml"),
        "version: 1\n"
        + "entities:\n"
        + "  - name: orders\n"
        + "    columns:\n"
        + "      - name: order_id\n"
        + "        type: integer\n"
        + "        primary_key: true\n"
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "    foreign_keys:\n"
        + "      - columns: [customer_id]\n"
        + "        references: \"ref('missing_entity')\"\n",
    )
    return project_dir


def test_dbt_export_compile_failure_returns_1_and_writes_nothing(
    tmp_path, monkeypatch, capfd
):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    root = str(tmp_path)
    project_dir = _make_project(root)

    cwd = os.path.join(root, "cwd")
    os.makedirs(cwd)
    monkeypatch.chdir(cwd)

    rc = interop_task.main(
        [
            "dbt",
            "export",
            "--project-dir",
            project_dir,
            "--profiles-dir",
            project_dir,
            "--out",
            "dbt",
        ]
    )

    captured = capfd.readouterr()

    assert rc == 1
    assert "missing_entity" in captured.err
    assert not os.path.exists(os.path.join(project_dir, "dbt"))
    assert not os.path.exists(os.path.join(cwd, "dbt"))
    assert not os.path.exists(os.path.join(root, "dbt"))