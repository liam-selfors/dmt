# hotdocs-criterion: sha256:d0a87725908248eeaa0b4c8d5a391cf80c993dbefa29d0d7314bf50ea91dba48
import os

import deploy_task


FAKE_EXECUTOR_TEMPLATE_HEAD = (
    "import os\n"
    "\n"
    "LOG_PATH = "
)

FAKE_EXECUTOR_BODY = (
    "\n"
    "\n"
    "class PolicyRefused(Exception):\n"
    "    pass\n"
    "\n"
    "\n"
    "class LockHeld(Exception):\n"
    "    def __init__(self, holder=None, acquired_at=None):\n"
    "        super().__init__('deploy lock held by ' + str(holder))\n"
    "        self.holder = holder\n"
    "        self.acquired_at = acquired_at\n"
    "\n"
    "\n"
    "def _log(line):\n"
    "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
    "        fh.write(line + '\\n')\n"
    "\n"
    "\n"
    "def apply(plan, connection, dialect, *, manifest, audit_schema, allow_destructive=False,\n"
    "          hooks_start=None, hooks_end=None, break_lock=False, repo_root=None):\n"
    "    _log('apply')\n"
    "    return {'invocation_id': '00000000-0000-0000-0000-000000000000', 'status': 'success',\n"
    "            'started_at': '2026-01-01T00:00:00Z', 'finished_at': '2026-01-01T00:00:00Z',\n"
    "            'steps': []}\n"
    "\n"
    "\n"
    "def read_previous(connection, dialect, audit_schema, project_name, target_name, *, repo_root=None):\n"
    "    _log('read_previous')\n"
    "    return None\n"
    "\n"
    "\n"
    "def audit_nodes(audit_schema, *, repo_root=None):\n"
    "    _log('audit_nodes')\n"
    "    return []\n"
    "\n"
    "\n"
    "def release_lock(connection, dialect, audit_schema, project_name, target_name, *, repo_root=None):\n"
    "    _log('release_lock ' + str(project_name) + '/' + str(target_name))\n"
    "    return 1\n"
)

FAKE_CONNECTORS_BODY = (
    "\n"
    "\n"
    "class ConnectionFailed(Exception):\n"
    "    pass\n"
    "\n"
    "\n"
    "class QueryError(Exception):\n"
    "    def __init__(self, sql=None, message=''):\n"
    "        super().__init__(message)\n"
    "        self.sql = sql\n"
    "        self.message = message\n"
    "\n"
    "\n"
    "class Connection:\n"
    "    def __init__(self, adapter_type):\n"
    "        self.adapter_type = adapter_type\n"
    "\n"
    "    def execute(self, sql, params=None):\n"
    "        return None\n"
    "\n"
    "    def query(self, sql, params=None):\n"
    "        return []\n"
    "\n"
    "    def begin(self):\n"
    "        return None\n"
    "\n"
    "    def commit(self):\n"
    "        return None\n"
    "\n"
    "    def rollback(self):\n"
    "        return None\n"
    "\n"
    "    def close(self):\n"
    "        return None\n"
    "\n"
    "    def __enter__(self):\n"
    "        return self\n"
    "\n"
    "    def __exit__(self, *exc):\n"
    "        self.close()\n"
    "        return False\n"
    "\n"
    "\n"
    "def driver_for(adapter_type):\n"
    "    return {'duckdb': 'duckdb'}.get(adapter_type, adapter_type)\n"
    "\n"
    "\n"
    "def connect(target, *, repo_root=None):\n"
    "    t = target['type'] if isinstance(target, dict) else getattr(target, 'type')\n"
    "    with open(LOG_PATH, 'a', encoding='utf-8') as fh:\n"
    "        fh.write('connect ' + str(t) + '\\n')\n"
    "    return Connection(t)\n"
)


def write_fakes(repo_root, log_path):
    ex_dir = repo_root / "gen" / "deploy-executor"
    ex_dir.mkdir(parents=True)
    (ex_dir / "deploy_executor.py").write_text(
        FAKE_EXECUTOR_TEMPLATE_HEAD + repr(str(log_path)) + FAKE_EXECUTOR_BODY,
        encoding="utf-8",
    )
    co_dir = repo_root / "gen" / "connectors"
    co_dir.mkdir(parents=True)
    (co_dir / "connectors.py").write_text(
        "LOG_PATH = " + repr(str(log_path)) + FAKE_CONNECTORS_BODY,
        encoding="utf-8",
    )


def write_project(project_dir):
    project_dir.mkdir(parents=True)
    (project_dir / "dmt_project.yml").write_text(
        "name: shop\nconfig-version: 1\n", encoding="utf-8"
    )
    (project_dir / "models").mkdir()
    db_path = str(project_dir / "dev.duckdb")
    (project_dir / "profiles.yml").write_text(
        "shop:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        "      path: " + repr(db_path) + "\n"
        "      schema: main\n",
        encoding="utf-8",
    )


def test_unlock_releases_stale_lock_and_reports_count(tmp_path, capsys):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "calls.log"
    write_fakes(repo_root, log_path)

    project_dir = tmp_path / "project"
    write_project(project_dir)

    rc = deploy_task.main(
        [
            "unlock",
            "--project-dir",
            str(project_dir),
            "--profiles-dir",
            str(project_dir),
        ],
        repo_root=str(repo_root),
    )
    out = capsys.readouterr().out

    assert rc == 0
    assert "Released 1 lock(s)" in out

    assert os.path.exists(str(log_path))
    lines = log_path.read_text(encoding="utf-8").splitlines()
    release_calls = [ln for ln in lines if ln.startswith("release_lock ")]
    assert release_calls == ["release_lock shop/dev"]