# hotdocs-criterion: sha256:2a3a6205912f0e08791ce0b6620565c48130ab381b8e85a4965a0db3ab52138d
import importlib.util
import sys
from dataclasses import dataclass, field as dc_field
from pathlib import Path
from types import SimpleNamespace

import pytest

import deploy_executor


HEADER = "plan has destructive changes and allow_destructive is false:"


FAKE_PLANNER_SOURCE = (
    "import json\n"
    "import os\n"
    "from dataclasses import dataclass, field, asdict\n"
    "\n"
    "\n"
    "class PlanError(Exception):\n"
    "    def __init__(self, messages):\n"
    "        self.messages = list(messages)\n"
    "        super().__init__('\\n'.join(self.messages))\n"
    "\n"
    "    def __str__(self):\n"
    "        return '\\n'.join(self.messages)\n"
    "\n"
    "\n"
    "@dataclass\n"
    "class PlanStep:\n"
    "    index: int\n"
    "    phase: str\n"
    "    kind: str\n"
    "    classification: str\n"
    "    unique_id: object\n"
    "    relation_key: str\n"
    "    sql: str\n"
    "    description: str\n"
    "    reasons: list = field(default_factory=list)\n"
    "\n"
    "\n"
    "@dataclass\n"
    "class Plan:\n"
    "    metadata: dict = field(default_factory=dict)\n"
    "    project_name: object = None\n"
    "    target_name: object = None\n"
    "    adapter_type: object = None\n"
    "    steps: list = field(default_factory=list)\n"
    "    summary: dict = field(default_factory=dict)\n"
    "    has_destructive: bool = False\n"
    "    enforcement: dict = field(default_factory=dict)\n"
    "    warnings: list = field(default_factory=list)\n"
    "    unmanaged: list = field(default_factory=list)\n"
    "\n"
    "\n"
    "@dataclass\n"
    "class StepGroup:\n"
    "    first: int\n"
    "    last: int\n"
    "    label: str\n"
    "    kind: str\n"
    "    classification: str\n"
    "    unique_id: object\n"
    "    description: str\n"
    "    steps: list = field(default_factory=list)\n"
    "\n"
    "\n"
    "def _f(value, name):\n"
    "    return value[name] if isinstance(value, dict) else getattr(value, name)\n"
    "\n"
    "\n"
    "def group_steps(steps):\n"
    "    groups = []\n"
    "    current = []\n"
    "    def key(s):\n"
    "        return (_f(s, 'description'), _f(s, 'kind'), _f(s, 'classification'), _f(s, 'unique_id'))\n"
    "    def close():\n"
    "        if not current:\n"
    "            return\n"
    "        first = _f(current[0], 'index')\n"
    "        last = _f(current[-1], 'index')\n"
    "        label = '[' + str(first) + ']' if first == last else '[' + str(first) + '-' + str(last) + ']'\n"
    "        s = current[0]\n"
    "        groups.append(StepGroup(first=first, last=last, label=label, kind=_f(s, 'kind'),\n"
    "                                classification=_f(s, 'classification'), unique_id=_f(s, 'unique_id'),\n"
    "                                description=_f(s, 'description'), steps=list(current)))\n"
    "    for s in steps:\n"
    "        if current and key(current[-1]) != key(s):\n"
    "            close()\n"
    "            current = []\n"
    "        current.append(s)\n"
    "    close()\n"
    "    return groups\n"
    "\n"
    "\n"
    "def plan(manifest, catalog, dialect, *, previous=None, select=None, strict=False, repo_root=None):\n"
    "    raise PlanError(['fake planner does not plan'])\n"
    "\n"
    "\n"
    "def plan_to_dict(p):\n"
    "    return asdict(p)\n"
    "\n"
    "\n"
    "def write_plan(p, target_dir):\n"
    "    os.makedirs(target_dir, exist_ok=True)\n"
    "    with open(os.path.join(target_dir, 'plan.json'), 'w') as fh:\n"
    "        json.dump(plan_to_dict(p), fh)\n"
    "    with open(os.path.join(target_dir, 'plan.sql'), 'w') as fh:\n"
    "        fh.write(render_sql(p))\n"
    "\n"
    "\n"
    "def read_plan(path):\n"
    "    with open(path) as fh:\n"
    "        d = json.load(fh)\n"
    "    steps = []\n"
    "    for s in d.get('steps', []):\n"
    "        s = dict(s)\n"
    "        s.setdefault('reasons', [])\n"
    "        steps.append(PlanStep(**s))\n"
    "    d['steps'] = steps\n"
    "    return Plan(**d)\n"
    "\n"
    "\n"
    "def render_sql(p):\n"
    "    return ''.join(_f(s, 'sql') + ';\\n' for s in p.steps)\n"
)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass
class _Manifest:
    metadata: dict = dc_field(default_factory=dict)
    project_name: object = "shop"
    target_name: object = "dev"
    adapter_type: object = "duckdb"
    defaults: dict = dc_field(default_factory=lambda: {"enforcement": "auto", "strict_constraints": False})
    nodes: dict = dc_field(default_factory=dict)
    api: object = None


class RecordingConnection:
    adapter_type = "duckdb"

    def __init__(self):
        self.statements = []
        self.calls = []

    def execute(self, sql, params=None):
        self.statements.append(sql)
        self.calls.append("execute")

    def query(self, sql, params=None):
        self.statements.append(sql)
        self.calls.append("query")
        return []

    def begin(self):
        self.calls.append("begin")

    def commit(self):
        self.calls.append("commit")

    def rollback(self):
        self.calls.append("rollback")

    def close(self):
        self.calls.append("close")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


@pytest.fixture
def planner(tmp_path):
    repo_root = tmp_path / "repo"
    pkg = repo_root / "gen" / "migration-planner"
    pkg.mkdir(parents=True)
    path = pkg / "migration_planner.py"
    path.write_text(FAKE_PLANNER_SOURCE)
    module = load_module(str(path), "migration_planner")
    return module, str(repo_root)


def _dialect():
    caps = SimpleNamespace(transactional_ddl=True, not_valid=False, index_blocks_alter=False)
    return SimpleNamespace(name="duckdb", variant=None, capabilities=caps,
                           quote_open='"', quote_close='"')


def _step(mod, index, phase, kind, classification, unique_id, relation_key, sql, description):
    return mod.PlanStep(
        index=index, phase=phase, kind=kind, classification=classification,
        unique_id=unique_id, relation_key=relation_key, sql=sql,
        description=description, reasons=[],
    )


def _plan(mod, steps, summary):
    return mod.Plan(
        metadata={"dmt_schema_version": 1},
        project_name="shop", target_name="dev", adapter_type="duckdb",
        steps=steps, summary=summary, has_destructive=True,
        enforcement={}, warnings=[], unmanaged=[],
    )


def _apply_refused(plan, conn, repo_root):
    with pytest.raises(deploy_executor.PolicyRefused) as excinfo:
        deploy_executor.apply(
            plan, conn, _dialect(),
            manifest=_Manifest(),
            audit_schema="dmt_meta",
            repo_root=repo_root,
        )
    return str(excinfo.value)


def test_single_destructive_step_refused_before_any_sql(planner):
    mod, repo_root = planner
    steps = [
        _step(mod, 1, "create_table", "create_table", "additive",
              "entity.shop.new", "core.new",
              "CREATE TABLE core.new (\n  id INTEGER\n)", "create table core.new"),
        _step(mod, 2, "drop", "drop_table", "destructive",
              "entity.shop.old", "core.old", "DROP TABLE core.old", "drop table core.old"),
    ]
    plan = _plan(mod, steps, {"additive": 1, "safe": 0, "destructive": 1})
    conn = RecordingConnection()

    message = _apply_refused(plan, conn, repo_root)

    assert message.splitlines()[0] == HEADER
    assert "[2] drop table core.old" in message
    assert conn.statements == []


def test_run_of_destructive_steps_listed_once(planner):
    mod, repo_root = planner
    steps = [
        _step(mod, 1, "rebuild", "rebuild", "destructive", "entity.shop.t", "core.t",
              "CREATE TABLE core.t__dmt_new (\n  x INTEGER\n)", "rebuild core.t: x"),
        _step(mod, 2, "rebuild", "rebuild", "destructive", "entity.shop.t", "core.t",
              "INSERT INTO core.t__dmt_new (x) SELECT x FROM core.t", "rebuild core.t: x"),
        _step(mod, 3, "rebuild", "rebuild", "destructive", "entity.shop.t", "core.t",
              "DROP TABLE core.t", "rebuild core.t: x"),
        _step(mod, 4, "alter_column", "drop_column", "destructive", "entity.shop.u", "core.u",
              "ALTER TABLE core.u DROP COLUMN c", "drop column core.u.c"),
    ]
    plan = _plan(mod, steps, {"additive": 0, "safe": 0, "destructive": 2})
    conn = RecordingConnection()

    message = _apply_refused(plan, conn, repo_root)

    assert message.splitlines()[0] == HEADER
    assert "[1-3] rebuild core.t: x" in message
    assert "[4] drop column core.u.c" in message
    assert message.count("rebuild core.t: x") == 1
    assert conn.statements == []