"""Deploy executor: applies a migration plan to a target safely.

Refuses destructive plans unless allowed, holds a per-project deploy lock,
runs hooks and steps (in one transaction where the platform supports
transactional DDL), records every apply in the audit tables and reports
each step's outcome.
"""

import datetime
import getpass
import importlib.util
import json
import os
import socket
import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import List, Optional


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    cur = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(cur) != "gen" and os.path.dirname(cur) != cur:
        cur = os.path.dirname(cur)
    return os.path.dirname(cur)


def _load(slug, modname, repo_root):
    base_dir = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base_dir is None or not os.path.isdir(base_dir):
        base_dir = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base_dir, modname + ".py")
    search = None
    if not os.path.isfile(path):
        pkg_dir = os.path.join(base_dir, modname)
        path = os.path.join(pkg_dir, "__init__.py")
        search = [pkg_dir]
    existing = sys.modules.get(modname)
    if existing is not None and os.path.realpath(
            getattr(existing, "__file__", None) or "") == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

class PolicyRefused(Exception):
    """Raised when a destructive plan is applied without allow_destructive."""


class LockHeld(Exception):
    """Raised when another invocation holds the deploy lock."""

    def __init__(self, holder, acquired_at):
        super().__init__(
            "deploy lock is held by %s since %s" % (holder, acquired_at))
        self.holder = holder
        self.acquired_at = acquired_at


@dataclass
class StepResult:
    index: int
    kind: str
    unique_id: Optional[str]
    sql: str
    status: str
    message: str = ""
    duration_ms: int = 0


@dataclass
class ApplyResult:
    invocation_id: str
    status: str
    started_at: str
    finished_at: str
    steps: List[StepResult] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (dt.microsecond // 1000)


def _holder():
    return "%s@%s" % (getpass.getuser(), socket.gethostname())


def _relations(dialect, audit_schema, repo_root):
    nodes = audit_nodes(audit_schema, repo_root=repo_root)
    return dialect.relation(nodes[0]), dialect.relation(nodes[1])


# ---------------------------------------------------------------------------
# Audit tables
# ---------------------------------------------------------------------------

def audit_nodes(audit_schema, *, repo_root=None):
    mt = _load("manifest-types", "manifest_types", repo_root)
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
        primary_key=mt.KeyConstraint(name="pk_dmt_audit",
                                     columns=["invocation_id"]),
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
    dc = _load("dialect-core", "dialect_core", repo_root)
    for sql in dialect.create_schema(audit_schema):
        connection.execute(sql)
    queries = dialect.introspection_queries([audit_schema])
    rows = connection.query(queries["tables"])
    present = set()
    for row in rows:
        if str(_get(row, "table_schema")).lower() == audit_schema.lower():
            present.add(str(_get(row, "table_name")).lower())
    for node in audit_nodes(audit_schema, repo_root=repo_root):
        if node.name.lower() in present:
            continue
        resolved = dc.resolve_enforcement(node, dialect.capabilities)
        for sql in dialect.create_table(node, _get(resolved, "modes")):
            connection.execute(sql)


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------

def apply(plan, connection, dialect, *, manifest, audit_schema,
          allow_destructive=False, hooks_start=None, hooks_end=None,
          break_lock=False, repo_root=None):
    invocation_id = str(uuid.uuid4())
    steps = sorted(_get(plan, "steps") or [], key=lambda s: _get(s, "index"))

    if _get(plan, "has_destructive") and not allow_destructive:
        lines = ["[%s] %s" % (_get(s, "index"), _get(s, "description"))
                 for s in steps if _get(s, "classification") == "destructive"]
        raise PolicyRefused(
            "refusing to apply a destructive plan without allow_destructive:\n"
            + "\n".join(lines))

    mt = _load("manifest-types", "manifest_types", repo_root)
    logging_mod = _load("dmt-logging", "dmt_logging", repo_root)

    _ensure_audit_tables(connection, dialect, audit_schema, repo_root)
    audit_rel, lock_rel = _relations(dialect, audit_schema, repo_root)
    q = dialect.quote_identifier

    project_name = _get(plan, "project_name")
    target_name = _get(plan, "target_name")
    lock_name = "%s/%s" % (project_name, target_name)

    # --- lock ---------------------------------------------------------------
    if break_lock:
        connection.execute(
            "DELETE FROM %s WHERE %s = ?" % (lock_rel, q("lock_name")),
            [lock_name])
    connection.execute(
        "INSERT INTO %s (%s, %s, %s, %s) VALUES (?, ?, ?, ?)" % (
            lock_rel, q("lock_name"), q("invocation_id"), q("holder"),
            q("acquired_at")),
        [lock_name, invocation_id, _holder(), _now()])
    lock_rows = connection.query(
        "SELECT %s, %s, %s FROM %s WHERE %s = ? ORDER BY %s, %s" % (
            q("invocation_id"), q("holder"), q("acquired_at"), lock_rel,
            q("lock_name"), q("acquired_at"), q("invocation_id")),
        [lock_name])
    delete_own = "DELETE FROM %s WHERE %s = ? AND %s = ?" % (
        lock_rel, q("lock_name"), q("invocation_id"))
    first = lock_rows[0]
    if _get(first, "invocation_id") != invocation_id:
        connection.execute(delete_own, [lock_name, invocation_id])
        raise LockHeld(_get(first, "holder"), _get(first, "acquired_at"))

    try:
        started = _now()
        connection.execute(
            "INSERT INTO %s (%s, %s, %s, %s, %s) VALUES (?, ?, ?, ?, ?)" % (
                audit_rel, q("invocation_id"), q("project_name"),
                q("target_name"), q("status"), q("started_at")),
            [invocation_id, project_name, target_name, "running", started])

        results = [
            StepResult(index=_get(s, "index"), kind=_get(s, "kind"),
                       unique_id=_get(s, "unique_id"), sql=_get(s, "sql"),
                       status="skipped")
            for s in steps
        ]

        transactional = _get(dialect.capabilities, "transactional_ddl")
        failed = False
        if transactional:
            connection.begin()
        try:
            for sql in hooks_start or []:
                connection.execute(sql)
            for step, result in zip(steps, results):
                _run_step(connection, logging_mod, invocation_id, step, result)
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

        finished = _now()
        succeeded = sum(1 for r in results if r.status == "success")
        status = "error" if failed else "success"
        manifest_json = None if failed else json.dumps(
            mt.manifest_to_dict(manifest))
        connection.execute(
            "UPDATE %s SET %s = ?, %s = ?, %s = ?, %s = ?, %s = ?, %s = ? "
            "WHERE %s = ?" % (
                audit_rel, q("status"), q("finished_at"), q("steps_total"),
                q("steps_succeeded"), q("dmt_version"), q("manifest_json"),
                q("invocation_id")),
            [status, finished, len(results), succeeded, mt.dmt_version(),
             manifest_json, invocation_id])

        return ApplyResult(invocation_id=invocation_id, status=status,
                           started_at=_iso(started), finished_at=_iso(finished),
                           steps=results)
    finally:
        connection.execute(delete_own, [lock_name, invocation_id])


def _run_step(connection, logging_mod, invocation_id, step, result):
    index = result.index
    kind = result.kind
    logging_mod.log("debug", "apply.step.start", "step %s started" % index,
                    index=index, kind=kind, invocation_id=invocation_id)
    before = time.monotonic()
    try:
        connection.execute(result.sql)
    except Exception as exc:
        result.duration_ms = int((time.monotonic() - before) * 1000)
        result.status = "error"
        result.message = str(exc)
        logging_mod.log("info", "apply.step.error",
                        "step %s failed: %s" % (index, exc),
                        index=index, kind=kind, invocation_id=invocation_id)
        raise
    result.duration_ms = int((time.monotonic() - before) * 1000)
    result.status = "success"
    logging_mod.log("info", "apply.step.done", _get(step, "description"),
                    index=index, kind=kind, invocation_id=invocation_id)


# ---------------------------------------------------------------------------
# read_previous / release_lock
# ---------------------------------------------------------------------------

def read_previous(connection, dialect, audit_schema, project_name,
                  target_name, *, repo_root=None):
    mt = _load("manifest-types", "manifest_types", repo_root)
    audit_rel, _ = _relations(dialect, audit_schema, repo_root)
    q = dialect.quote_identifier
    sql = "SELECT %s FROM %s WHERE %s = ? AND %s = ? AND %s = ? ORDER BY %s DESC" % (
        q("manifest_json"), audit_rel, q("project_name"), q("target_name"),
        q("status"), q("finished_at"))
    try:
        rows = connection.query(dialect.limit_query(sql, 1),
                                [project_name, target_name, "success"])
    except Exception:
        return None
    if not rows:
        return None
    return mt.manifest_from_dict(json.loads(_get(rows[0], "manifest_json")))


def release_lock(connection, dialect, audit_schema, project_name,
                 target_name, *, repo_root=None):
    _, lock_rel = _relations(dialect, audit_schema, repo_root)
    q = dialect.quote_identifier
    lock_name = "%s/%s" % (project_name, target_name)
    rows = connection.query(
        "SELECT %s FROM %s WHERE %s = ?" % (
            q("invocation_id"), lock_rel, q("lock_name")),
        [lock_name])
    connection.execute(
        "DELETE FROM %s WHERE %s = ?" % (lock_rel, q("lock_name")),
        [lock_name])
    return len(rows)
