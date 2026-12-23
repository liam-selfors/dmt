# hotdocs-criterion: sha256:e50026785cbff73ad8149808f3dedace7140513c271ef62fc6da172ce2e0a91d
import os

import interop_task


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _build_project(root):
    project_dir = os.path.join(root, "shop")
    os.makedirs(project_dir, exist_ok=True)
    _write(
        os.path.join(project_dir, "dmt_project.yml"),
        "name: shop\n" + "config-version: 1\n",
    )
    db_path = os.path.join(root, "dev.duckdb")
    _write(
        os.path.join(project_dir, "profiles.yml"),
        "shop:\n"
        + "  target: dev\n"
        + "  outputs:\n"
        + "    dev:\n"
        + "      type: duckdb\n"
        + "      path: " + repr(db_path) + "\n"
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


def test_ac_itask_009_unresolved_ref_fails_and_writes_nothing(tmp_path, monkeypatch, capfd):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    root = str(tmp_path)
    project_dir = _build_project(root)
    work_dir = os.path.join(root, "work")
    os.makedirs(work_dir, exist_ok=True)
    monkeypatch.chdir(work_dir)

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

    assert rc == 1, "expected exit code 1, got " + repr(rc) + "; stderr=" + repr(captured.err)
    assert "missing_entity" in captured.err, "stderr was " + repr(captured.err)
    assert not os.path.exists(os.path.join(work_dir, "dbt"))
    assert not os.path.exists(os.path.join(project_dir, "dbt"))