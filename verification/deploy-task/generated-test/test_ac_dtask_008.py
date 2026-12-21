# hotdocs-criterion: sha256:3c8927d6eaa6c9bc72c064b77bb9c4d21ee4d495b157b6cf9abc8a0cdb832f8f
"""AC-DTASK-008: `dmt unlock` releases a stale deploy lock and reports the count.

Given an applied duckdb project with a stale lock row for "shop/dev"
When main(["unlock", "--project-dir", dir]) runs
Then it returns 0 and prints "Released 1 lock(s)"

The deploy-executor dependency is faked under a fresh repo_root so that its
`release_lock` reports the one stale lock row it deleted. The fake logs every
call to a file the test controls.
"""

import os

import deploy_task


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _fake_deploy_executor_source(log_path):
    return (
        "import json\n"
        "\n"
        "LOG_PATH = " + repr(log_path) + "\n"
        "\n"
        "\n"
        "class PolicyRefused(Exception):\n"
        "    pass\n"
        "\n"
        "\n"
        "class LockHeld(Exception):\n"
        "    def __init__(self, holder=None, acquired_at=None, *args):\n"
        "        super().__init__(holder, acquired_at, *args)\n"
        "        self.holder = holder\n"
        "        self.acquired_at = acquired_at\n"
        "\n"
        "\n"
        "def _log(entry):\n"
        "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
        "        fh.write(json.dumps(entry) + '\\n')\n"
        "\n"
        "\n"
        "def apply(plan, connection, dialect, *, manifest, audit_schema,\n"
        "          allow_destructive=False, hooks_start=None, hooks_end=None,\n"
        "          break_lock=False, repo_root=None):\n"
        "    _log({'call': 'apply'})\n"
        "    raise AssertionError('apply is not expected during unlock')\n"
        "\n"
        "\n"
        "def read_previous(connection, dialect, audit_schema, project_name,\n"
        "                  target_name, *, repo_root=None):\n"
        "    _log({'call': 'read_previous'})\n"
        "    return None\n"
        "\n"
        "\n"
        "def audit_nodes(audit_schema, *, repo_root=None):\n"
        "    _log({'call': 'audit_nodes'})\n"
        "    raise AssertionError('audit_nodes is not expected during unlock')\n"
        "\n"
        "\n"
        "def release_lock(connection, dialect, audit_schema, project_name,\n"
        "                 target_name, *, repo_root=None):\n"
        "    _log({'call': 'release_lock', 'audit_schema': audit_schema,\n"
        "          'project_name': project_name, 'target_name': target_name})\n"
        "    # One stale lock row for '<project>/<target>' was present and deleted.\n"
        "    return 1\n"
    )


def test_ac_dtask_008_unlock_releases_stale_lock(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("DMT_PROFILES_DIR", raising=False)
    monkeypatch.delenv("DMT_TARGET", raising=False)

    repo_root = tmp_path / "repo"
    project_dir = tmp_path / "project"
    log_path = str(tmp_path / "release_lock_calls.log")

    # Fake deploy-executor, flat-module shape.
    _write(
        str(repo_root / "gen" / "deploy-executor" / "deploy_executor.py"),
        _fake_deploy_executor_source(log_path),
    )

    # A minimal project "shop" with a duckdb target "dev".
    _write(str(project_dir / "dmt_project.yml"), "name: shop\nconfig-version: 1\n")
    _write(
        str(project_dir / "models" / "customer.yml"),
        "version: 1\n"
        "entities:\n"
        "  - name: customer\n"
        "    columns:\n"
        "      - name: customer_id\n"
        "        type: bigint\n"
        "        primary_key: true\n",
    )
    db_path = str(tmp_path / "dev.duckdb")
    _write(
        str(project_dir / "profiles.yml"),
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
    )

    rc = deploy_task.main(
        ["unlock", "--project-dir", str(project_dir)], repo_root=str(repo_root)
    )
    out = capsys.readouterr().out

    assert rc == 0, out
    assert "Released 1 lock(s)" in out

    # release_lock was called for the project and target.
    import json

    assert os.path.isfile(log_path), "fake deploy-executor was not used"
    with open(log_path, encoding="utf-8") as fh:
        calls = [json.loads(line) for line in fh if line.strip()]
    releases = [c for c in calls if c.get("call") == "release_lock"]
    assert len(releases) == 1, calls
    assert releases[0]["project_name"] == "shop"
    assert releases[0]["target_name"] == "dev"