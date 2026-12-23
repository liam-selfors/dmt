"""Deploy executor: applies a migration plan to a target safely.

Destructive gating, audit tables, the per-project deploy lock, hooks,
transactional and sequential execution, step results and reading the
previously applied manifest.
"""

import dataclasses
import datetime
import getpass
import importlib.util
import json
import os
import socket
import sys
import time
import uuid


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(name, slug, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key)


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

class PolicyRefused(Exception):
    pass


class LockHeld(Exception):
    def __init__(self, holder, acquired_at):
        self.holder = holder
        self.acquired_at = acquired_at
        super().__init__(
            "deploy lock held by %s since %s" % (holder, acquired_at)
        )


@dataclasses.dataclass
class StepResult:
    index: int
    kind: str
    unique_id: object
    sql: str
    status: str
    message: str = ""
    duration_ms: int = 0


@dataclasses.dataclass
class ApplyResult:
    invocation_id: str
    status: str
    started_at: str
    finished_at: str
    steps: list = dataclasses.field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _lock_name(project_name, target_name):
    return "%s/%s" % (project_name, target_name)


def _holder():
    return "%s@%s" % (getpass.getuser(), socket.gethostname())


def _relations(dialect, audit_schema, repo_root):
    audit, lock = audit_nodes(audit_schema, repo_root=repo_root)
    return dialect.relation(audit), dialect.relation(lock)


def _error_text(exc):
    return getattr(exc, "message", None) or str(exc)


def _destructive_message(steps):
    runs = []
    current = None
    for step in steps:
        if _get(step, "classification") != "destructive":
            current = None
            continue
        key = (_get(step, "description"), _get(step, "unique_id"))
        if current is not None and current["key"] == key:
            current["last"] = _get(step, "index")
            continue
        current = {"key": key, "first": _get(step, "index"), "last": _get(step, "index")}
        runs.append(current)
    lines = []
    for run in runs:
        if run["first"] == run["last"]:
            label = "[%s]" % run["first"]
        else:
            label = "[%s-%s]" % (run["first"], run["last"])
        lines.append("%s %s" % (label, run["key"][0]))
    return "plan contains destructive changes (allow_destructive is required):\n" + "\n".join(lines)


# ---------------------------------------------------------------------------
# Audit tables
# ---------------------------------------------------------------------------

def audit_nodes(audit_schema, *, repo_root=None):
    mt = _load("manifest_types", "manifest-types", repo_root)
    Column = mt.Column

    audit = mt.Node(
        unique_id="table.%s.dmt_audit" % audit_schema,
        resource_type="table",
        name="dmt_audit",
        schema=audit_schema,
        columns=[
            Column(name="invocation_id", type="string(36)", nullable=False),
            Column(name="project_name", type="string(256)"),
            Column(name="target_name", type="string(256)"),
            Column(name="status", type="string(16)"),
            Column(name="started_at", type="timestamp_tz"),
            Column(name="finished_at", type="timestamp_tz"),
            Column(name="dmt_version", type="string(32)"),
            Column(name="steps_total", type="integer"),
            Column(name="steps_succeeded", type="integer"),
            Column(name="manifest_json", type="string"),
        ],
        primary_key=mt.KeyConstraint(name="pk_dmt_audit", columns=["invocation_id"]),
    )
    lock = mt.Node(
        unique_id="table.%s.dmt_deploy_lock" % audit_schema,
        resource_type="table",
        name="dmt_deploy_lock",
        schema=audit_schema,
        columns=[
            Column(name="lock_name", type="string(512)", nullable=False),
            Column(name="invocation_id", type="string(36)", nullable=False),
            Column(name="holder", type="string(256)"),
            Column(name="acquired_at", type="timestamp_tz", nullable=False),
        ],
    )
    return [audit, lock]


def _ensure_audit_tables(connection, dialect, audit_schema, repo_root):
    dc = _load("dialect_core", "dialect-core", repo_root)
    for sql in dialect.create_schema(audit_schema):
        connection.execute(sql)
    queries = dialect.introspection_queries([audit_schema])
    rows = connection.query(_get(queries, "tables"))
    present = {str(_get(r, "table_name")).lower() for r in rows}
    for node in audit_nodes(audit_schema, repo_root=repo_root):
        if node.name.lower() in present:
            continue
        resolved = dc.resolve_enforcement(node, dialect.capabilities)
        modes = _get(resolved, "modes")
        for sql in dialect.create_table(node, modes):
            connection.execute(sql)


# ---------------------------------------------------------------------------
# Lock
# ---------------------------------------------------------------------------

def _acquire_lock(connection, lock_rel, lock_name, invocation_id, break_lock):
    if break_lock:
        connection.execute(
            "DELETE FROM %s WHERE lock_name = ?" % lock_rel, [lock_name]
        )
    connection.execute(
        "INSERT INTO %s (lock_name, invocation_id, holder, acquired_at) "
        "VALUES (?, ?, ?, ?)" % lock_rel,
        [lock_name, invocation_id, _holder(), _now()],
    )
    rows = connection.query(
        "SELECT lock_name, invocation_id, holder, acquired_at FROM %s "
        "WHERE lock_name = ? ORDER BY acquired_at, invocation_id" % lock_rel,
        [lock_name],
    )
    first = rows[0]
    if _get(first, "invocation_id") != invocation_id:
        _delete_own_lock(connection, lock_rel, lock_name, invocation_id)
        raise LockHeld(_get(first, "holder"), _get(first, "acquired_at"))


def _delete_own_lock(connection, lock_rel, lock_name, invocation_id):
    connection.execute(
        "DELETE FROM %s WHERE lock_name = ? AND invocation_id = ?" % lock_rel,
        [lock_name, invocation_id],
    )


def release_lock(connection, dialect, audit_schema, project_name, target_name, *, repo_root=None):
    _, lock_rel = _relations(dialect, audit_schema, repo_root)
    lock_name = _lock_name(project_name, target_name)
    rows = connection.query(
        "SELECT invocation_id FROM %s WHERE lock_name = ?" % lock_rel, [lock_name]
    )
    connection.execute("DELETE FROM %s WHERE lock_name = ?" % lock_rel, [lock_name])
    return len(rows)


# ---------------------------------------------------------------------------
# Previous manifest
# ---------------------------------------------------------------------------

def read_previous(connection, dialect, audit_schema, project_name, target_name, *, repo_root=None):
    mt = _load("manifest_types", "manifest-types", repo_root)
    audit_rel, _ = _relations(dialect, audit_schema, repo_root)
    sql = (
        "SELECT manifest_json FROM %s WHERE project_name = ? AND target_name = ? "
        "AND status IN (?, ?) ORDER BY finished_at DESC" % audit_rel
    )
    try:
        rows = connection.query(
            dialect.limit_query(sql, 1),
            [project_name, target_name, "success", "partial"],
        )
    except Exception:
        return None
    if not rows:
        return None
    return mt.manifest_from_dict(json.loads(_get(rows[0], "manifest_json")))


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

class _Runner:
    def __init__(self, connection, logging, invocation_id, results, groups):
        self.connection = connection
        self.logging = logging
        self.invocation_id = invocation_id
        self.results = results
        self.group_by_last = {_get(g, "last"): g for g in groups}

    def hooks(self, statements):
        for sql in statements or []:
            try:
                self.connection.execute(sql)
            except Exception:
                return False
        return True

    def step(self, step):
        index = _get(step, "index")
        kind = _get(step, "kind")
        result = self.results[index]
        self.logging.log(
            "debug", "apply.step.start", _get(step, "description"),
            index=index, kind=kind, invocation_id=self.invocation_id,
        )
        before = time.monotonic()
        try:
            self.connection.execute(_get(step, "sql"))
        except Exception as exc:
            result.duration_ms = int((time.monotonic() - before) * 1000)
            result.status = "error"
            result.message = _error_text(exc)
            self.logging.log(
                "info", "apply.step.error",
                "step %s failed: %s" % (index, result.message),
                index=index, kind=kind, invocation_id=self.invocation_id,
            )
            return False
        result.duration_ms = int((time.monotonic() - before) * 1000)
        result.status = "success"
        group = self.group_by_last.get(index)
        if group is not None and all(
            self.results[_get(s, "index")].status == "success"
            for s in _get(group, "steps")
        ):
            self.logging.log(
                "info", "apply.step.done", _get(group, "description"),
                index=_get(group, "first"), last=_get(group, "last"),
                label=_get(group, "label"), kind=_get(group, "kind"),
                invocation_id=self.invocation_id,
            )
        return True

    def run_steps(self, steps, transactional):
        """Run steps (in a transaction when asked); return success."""
        executed = []
        ok = True
        for step in steps:
            if not self.step(step):
                ok = False
                break
            executed.append(self.results[_get(step, "index")])
        if transactional and not ok:
            self.connection.rollback()
            for result in executed:
                result.status = "rolled_back"
        return ok, executed


def apply(plan, connection, dialect, *, manifest, audit_schema, allow_destructive=False,
          hooks_start=None, hooks_end=None, break_lock=False, repo_root=None):
    steps = sorted(_get(plan, "steps"), key=lambda s: _get(s, "index"))
    if _get(plan, "has_destructive") and not allow_destructive:
        raise PolicyRefused(_destructive_message(steps))

    mt = _load("manifest_types", "manifest-types", repo_root)
    mp = _load("migration_planner", "migration-planner", repo_root)
    logging = _load("dmt_logging", "dmt-logging", repo_root)

    invocation_id = str(uuid.uuid4())
    started = _now()
    project_name = _get(plan, "project_name")
    target_name = _get(plan, "target_name")
    lock_name = _lock_name(project_name, target_name)

    _ensure_audit_tables(connection, dialect, audit_schema, repo_root)
    audit_rel, lock_rel = _relations(dialect, audit_schema, repo_root)
    _acquire_lock(connection, lock_rel, lock_name, invocation_id, break_lock)

    try:
        connection.execute(
            "INSERT INTO %s (invocation_id, project_name, target_name, status, started_at) "
            "VALUES (?, ?, ?, ?, ?)" % audit_rel,
            [invocation_id, project_name, target_name, "running", started],
        )

        results = {}
        for step in steps:
            results[_get(step, "index")] = StepResult(
                index=_get(step, "index"),
                kind=_get(step, "kind"),
                unique_id=_get(step, "unique_id"),
                sql=_get(step, "sql"),
                status="skipped",
            )
        groups = list(mp.group_steps(steps))
        runner = _Runner(connection, logging, invocation_id, results, groups)
        transactional = bool(_get(_get(dialect, "capabilities"), "transactional_ddl"))

        main_steps = [s for s in steps if _get(s, "phase") != "validate"]
        validate_groups = [
            g for g in groups if _get(_get(g, "steps")[0], "phase") == "validate"
        ]

        if transactional:
            connection.begin()
        main_ok = runner.hooks(hooks_start)
        executed = []
        if main_ok:
            main_ok, executed = runner.run_steps(main_steps, False)
        if main_ok:
            main_ok = runner.hooks(hooks_end)
        if transactional:
            if main_ok:
                connection.commit()
            else:
                connection.rollback()
                for result in executed:
                    if result.status == "success":
                        result.status = "rolled_back"

        validate_ok = True
        if main_ok:
            for group in validate_groups:
                if transactional:
                    connection.begin()
                ok, _ = runner.run_steps(_get(group, "steps"), transactional)
                if transactional and ok:
                    connection.commit()
                validate_ok = validate_ok and ok

        if not main_ok:
            status = "error"
        elif validate_ok:
            status = "success"
        else:
            status = "partial"

        finished = _now()
        manifest_json = None
        if status != "error":
            manifest_json = json.dumps(mt.manifest_to_dict(manifest))
        succeeded = sum(1 for r in results.values() if r.status == "success")
        connection.execute(
            "UPDATE %s SET status = ?, finished_at = ?, steps_total = ?, "
            "steps_succeeded = ?, dmt_version = ?, manifest_json = ? "
            "WHERE invocation_id = ?" % audit_rel,
            [status, finished, len(steps), succeeded, mt.dmt_version(),
             manifest_json, invocation_id],
        )
    finally:
        _delete_own_lock(connection, lock_rel, lock_name, invocation_id)

    return ApplyResult(
        invocation_id=invocation_id,
        status=status,
        started_at=_iso(started),
        finished_at=_iso(finished),
        steps=[results[_get(s, "index")] for s in steps],
    )
