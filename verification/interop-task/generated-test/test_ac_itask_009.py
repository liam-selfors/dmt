# hotdocs-criterion: sha256:1866b2fb4f0a49b39dc8ce7a3e6565367437f2a8fe189a30c86fadb17636ab73
"""AC-ITASK-009: `dmt dbt export` returns 1 on a compile failure, reports it
on stderr, and writes nothing."""

import os

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _make_project(project_dir):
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
        + "      path: ':memory:'\n"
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
        + "      - name: customer_id\n"
        + "        type: integer\n"
        + "    primary_key: [order_id]\n"
        + "    foreign_keys:\n"
        + "      - columns: [customer_id]\n"
        + "        references: ref('missing_entity')\n",
    )


def test_ac_itask_009_dbt_export_compile_failure(tmp_path, monkeypatch, capfd):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    project_dir = str(tmp_path / "shop")
    _make_project(project_dir)

    work_dir = tmp_path / "work"
    work_dir.mkdir()
    monkeypatch.chdir(str(work_dir))

    rc = interop_task.main(
        ["dbt", "export", "--project-dir", project_dir, "--out", "dbt"]
    )
    captured = capfd.readouterr()

    assert rc == 1
    assert "missing_entity" in captured.err
    # --out is taken relative to the current directory; nothing must exist
    # there, nor (defensively) under the project directory.
    assert not (work_dir / "dbt").exists()
    assert not os.path.exists(os.path.join(project_dir, "dbt"))