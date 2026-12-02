"""Deploy executor: applies a plan to a target safely.

Destructive gating, audit tables, the per-project deploy lock, hooks,
transactional and sequential execution, step results, reading the
previous manifest and breaking a stale lock.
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
from typing import List, Optional


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(name, repo_root):
    slug = name.replace("_", "-")
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    real = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == real:
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

class PolicyRefused(Exception):
    """Raised when a destructive plan is applied without allow_destructive."""


class LockHeld(Exception):
    """Raised when another apply holds the deploy lock."""

    def __init__(self, holder, acquired_at):
        self.holder = holder
        self.acquired_at = acquired_at
        super().__init__(
            "deploy lock is held by %s since %s" % (holder, acquired_at))


@dataclasses.dataclass
class StepResult:
    index: int = 0
    kind: str = ""
    unique_id: Optional[str] = None
    sql: str = ""
    status: str = "skipped"
    message: str = ""
    duration_ms: int = 0


@dataclasses.dataclass
class ApplyResult:
    invocation_id: str = ""
    status: str = "success"
    started_at: str = ""
    finished_at: str = ""
    steps: List[StepResult] = dataclasses.field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%S.%fZ")


def _holder():
    return "%s@%s" % (getpass.getuser(), socket.gethostname())


def _lock_name(project_name, target_name):
    return "%s/%s" % (project_name, target_name)


def _relations(dialect, audit_schema, repo_root):
    audit, lock = audit_nodes(audit_schema, repo_root=repo_root)
    return dialect.relation(audit), dialect.relation(lock)


def _destructive_message(steps):
    runs = []
    for step in steps:
        if _get(step, "classification") != "destructive":
            runs.append(None)
            continue
        index = _get(step, "index")
        description = _get(step, "description")
        unique_id = _get(step, "unique_id")
        last = runs[-1] if runs else None
        if (last is not None and last[2] == description
                and last[3] == unique_id):
            last[1] = index
        else:
            runs.append([index, index, description, unique_id])
    lines = []
    for run in runs:
        if run is None:
            continue
        if run[0] == run[1]:
            lines.append("[%s] %s" % (run[0], run[2]))
        else:
            lines.append("[%s-%s] %s" % (run[0], run[1], run[2]))
    return ("refusing to apply a destructive plan without allow_destructive:\n"
            + "\n".join(lines))


def _ensure_audit_tables(connection, dialect, audit_schema, repo_root):
    dialect_core = _load("dialect_core", repo_root)
    for sql in dialect.create_schema(audit_schema):
        connection.execute(sql)
    queries = dialect.introspection_queries([audit_schema])
    rows = connection.query(_get(queries, "tables"))
    present = {str(_get(row, "table_name")).lower() for row in rows}
    capabilities = _get(dialect, "capabilities")
    for node in audit_nodes(audit_schema, repo_root=repo_root):
        if node.name.lower() in present:
            continue
        resolved = dialect_core.resolve_enforcement(node, capabilities)
        for sql in dialect.create_table(node, _get(resolved, "modes")):
            connection.execute(sql)


# ---------------------------------------------------------------------------
# Library
# ---------------------------------------------------------------------------

def audit_nodes(audit_schema, *, repo_root=None):
    mt = _load("manifest_types", repo_root)

    def col(name, type_, nullable=True):
        return mt.Column(name=name, type=type_, nullable=nullable)

    audit = mt.Node(
        unique_id="table.%s.dmt_audit" % audit_schema,
        resource_type="table",
        name="dmt_audit",
        schema=audit_schema,
        columns=[
            col("invocation_id", "string(36)", False),
            col("project_name", "string(256)"),
            col("target_name", "string(256)"),
            col("status", "string(16)"),
            col("started_at", "timestamp_tz"),
            col("finished_at", "timestamp_tz"),
            col("dmt_version", "string(32)"),
            col("steps_total", "integer"),
            col("steps_succeeded", "integer"),
            col("manifest_json", "string"),
        ],
        primary_key=mt.KeyConstraint(name="pk_dmt_audit",
                                     columns=["invocation_id"]),
    )
    lock = mt.Node(
        unique_id="table.%s.dmt_deploy_lock" % audit_schema,
        resource_type="table",
        name="dmt_deploy_lock",
        schema=audit_schema,
        columns=[
            col("lock_name", "string(512)", False),
            col("invocation_id", "string(36)", False),
            col("holder", "string(256)"),
            col("acquired_at", "timestamp_tz", False),
        ],
    )
    return [audit, lock]


def apply(plan, connection, dialect, *, manifest, audit_schema,
          allow_destructive=False, hooks_start=None, hooks_end=None,
          break_lock=False, repo_root=None):
    steps = sorted(_get(plan, "steps") or [], key=lambda s: _get(s, "index"))
    if _get(plan, "has_destructive") and not allow_destructive:
        raise PolicyRefused(_destructive_message(steps))

    mt = _load("manifest_types", repo_root)
    logging = _load("dmt_logging", repo_root)

    _ensure_audit_tables(connection, dialect, audit_schema, repo_root)
    audit_rel, lock_rel = _relations(dialect, audit_schema, repo_root)

    invocation_id = str(uuid.uuid4())
    project_name = _get(plan, "project_name")
    target_name = _get(plan, "target_name")
    lock_name = _lock_name(project_name, target_name)

    if break_lock:
        connection.execute(
            "DELETE FROM %s WHERE lock_name = ?" % lock_rel, [lock_name])
    connection.execute(
        "INSERT INTO %s (lock_name, invocation_id, holder, acquired_at) "
        "VALUES (?, ?, ?, ?)" % lock_rel,
        [lock_name, invocation_id, _holder(), _now()])
    holders = connection.query(
        "SELECT invocation_id, holder, acquired_at FROM %s "
        "WHERE lock_name = ? ORDER BY acquired_at, invocation_id" % lock_rel,
        [lock_name])
    first = holders[0]
    if _get(first, "invocation_id") != invocation_id:
        connection.execute(
            "DELETE FROM %s WHERE invocation_id = ?" % lock_rel,
            [invocation_id])
        raise LockHeld(_get(first, "holder"), _get(first, "acquired_at"))

    try:
        started_at = _now()
        connection.execute(
            "INSERT INTO %s (invocation_id, project_name, target_name, "
            "status, started_at) VALUES (?, ?, ?, ?, ?)" % audit_rel,
            [invocation_id, project_name, target_name, "running", started_at])

        results = [
            StepResult(index=_get(s, "index"), kind=_get(s, "kind"),
                       unique_id=_get(s, "unique_id"), sql=_get(s, "sql"))
            for s in steps
        ]
        transactional = _get(_get(dialect, "capabilities"),
                             "transactional_ddl")
        failed = False
        if transactional:
            connection.begin()
        try:
            for sql in hooks_start or []:
                connection.execute(sql)
            for step, result in zip(steps, results):
                logging.log("debug", "apply.step.start",
                            "step %s started" % result.index,
                            index=result.index, kind=result.kind,
                            invocation_id=invocation_id)
                before = time.monotonic()
                try:
                    connection.execute(result.sql)
                except Exception as exc:
                    result.duration_ms = int(
                        (time.monotonic() - before) * 1000)
                    result.status = "error"
                    result.message = str(exc)
                    logging.log("info", "apply.step.error",
                                "step %s failed: %s" % (result.index, exc),
                                index=result.index, kind=result.kind,
                                invocation_id=invocation_id)
                    raise
                result.duration_ms = int((time.monotonic() - before) * 1000)
                result.status = "success"
                logging.log("info", "apply.step.done",
                            _get(step, "description"),
                            index=result.index, kind=result.kind,
                            invocation_id=invocation_id)
            for sql in hooks_end or []:
                connection.execute(sql)
            if transactional:
                connection.commit()
        except Exception:
            failed = True
            if transactional:
                connection.rollback()
                for result in results:
                    if result.status == "success":
                        result.status = "rolled_back"

        status = "error" if failed else "success"
        finished_at = _now()
        succeeded = sum(1 for r in results if r.status == "success")
        manifest_json = (None if failed
                         else json.dumps(mt.manifest_to_dict(manifest)))
        connection.execute(
            "UPDATE %s SET status = ?, finished_at = ?, steps_total = ?, "
            "steps_succeeded = ?, dmt_version = ?, manifest_json = ? "
            "WHERE invocation_id = ?" % audit_rel,
            [status, finished_at, len(results), succeeded,
             mt.dmt_version(), manifest_json, invocation_id])
    finally:
        connection.execute(
            "DELETE FROM %s WHERE invocation_id = ?" % lock_rel,
            [invocation_id])

    return ApplyResult(invocation_id=invocation_id, status=status,
                       started_at=started_at, finished_at=finished_at,
                       steps=results)


def read_previous(connection, dialect, audit_schema, project_name,
                  target_name, *, repo_root=None):
    mt = _load("manifest_types", repo_root)
    audit_rel, _ = _relations(dialect, audit_schema, repo_root)
    sql = dialect.limit_query(
        "SELECT manifest_json FROM %s WHERE project_name = ? "
        "AND target_name = ? AND status = ? ORDER BY finished_at DESC"
        % audit_rel, 1)
    try:
        rows = connection.query(sql, [project_name, target_name, "success"])
    except Exception:
        return None
    if not rows:
        return None
    return mt.manifest_from_dict(json.loads(_get(rows[0], "manifest_json")))


def release_lock(connection, dialect, audit_schema, project_name,
                 target_name, *, repo_root=None):
    _, lock_rel = _relations(dialect, audit_schema, repo_root)
    lock_name = _lock_name(project_name, target_name)
    rows = connection.query(
        "SELECT invocation_id FROM %s WHERE lock_name = ?" % lock_rel,
        [lock_name])
    connection.execute(
        "DELETE FROM %s WHERE lock_name = ?" % lock_rel, [lock_name])
    return len(rows)
