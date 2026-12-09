"""Deploy executor: applies a migration plan to a target safely.

Refuses destructive plans unless allowed, holds a per-project deploy lock,
runs hooks and steps (in one transaction where the platform supports
transactional DDL), records every apply in the audit table together with
the applied manifest, and reports each step's outcome.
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
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(os.path.realpath(path))]
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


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
# Audit tables
# ---------------------------------------------------------------------------

_AUDIT_COLUMNS = [
    ("invocation_id", "string(36)", False),
    ("project_name", "string(256)", True),
    ("target_name", "string(256)", True),
    ("status", "string(16)", True),
    ("started_at", "timestamp_tz", True),
    ("finished_at", "timestamp_tz", True),
    ("dmt_version", "string(32)", True),
    ("steps_total", "integer", True),
    ("steps_succeeded", "integer", True),
    ("manifest_json", "string", True),
]

_LOCK_COLUMNS = [
    ("lock_name", "string(512)", False),
    ("invocation_id", "string(36)", False),
    ("holder", "string(256)", True),
    ("acquired_at", "timestamp_tz", False),
]


def audit_nodes(audit_schema, *, repo_root=None):
    mt = _load("manifest-types", "manifest_types", repo_root)

    def node(name, columns, primary_key):
        return mt.Node(
            unique_id="table.%s.%s" % (audit_schema, name),
            resource_type="table",
            name=name,
            schema=audit_schema,
            columns=[mt.Column(name=c, type=t, nullable=n) for c, t, n in columns],
            primary_key=primary_key,
        )

    return [
        node("dmt_audit", _AUDIT_COLUMNS,
             mt.KeyConstraint(name="pk_dmt_audit", columns=["invocation_id"])),
        node("dmt_deploy_lock", _LOCK_COLUMNS, None),
    ]


def _ensure_audit_tables(connection, dialect, audit_schema, nodes, repo_root):
    dc = _load("dialect-core", "dialect_core", repo_root)
    for sql in dialect.create_schema(audit_schema):
        connection.execute(sql)
    tables_sql = dialect.introspection_queries([audit_schema])["tables"]
    present = {str(_get(row, "table_name")).lower()
               for row in connection.query(tables_sql)}
    for node in nodes:
        if node.name.lower() in present:
            continue
        resolved = dc.resolve_enforcement(node, _get(dialect, "capabilities"))
        for sql in dialect.create_table(node, _get(resolved, "modes")):
            connection.execute(sql)


def _cols(dialect, names):
    return ", ".join(dialect.quote_identifier(n) for n in names)


def _lock_name(project_name, target_name):
    return "%s/%s" % (project_name, target_name)


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(dt):
    return dt.isoformat().replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Destructive gating
# ---------------------------------------------------------------------------

def _refusal_message(steps):
    runs = []
    run = None
    for step in steps:
        if _get(step, "classification") != "destructive":
            run = None
            continue
        if run is not None and \
                _get(run[0], "description") == _get(step, "description") and \
                _get(run[0], "unique_id") == _get(step, "unique_id"):
            run.append(step)
        else:
            run = [step]
            runs.append(run)
    lines = []
    for r in runs:
        first = _get(r[0], "index")
        last = _get(r[-1], "index")
        label = "[%s]" % first if len(r) == 1 else "[%s-%s]" % (first, last)
        lines.append("  %s %s" % (label, _get(r[0], "description")))
    return ("refusing to apply a plan with destructive steps "
            "without allow_destructive:\n" + "\n".join(lines))


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------

def apply(plan, connection, dialect, *, manifest, audit_schema,
          allow_destructive=False, hooks_start=None, hooks_end=None,
          break_lock=False, repo_root=None):
    steps = list(_get(plan, "steps"))
    if _get(plan, "has_destructive") and not allow_destructive:
        raise PolicyRefused(_refusal_message(steps))

    mt = _load("manifest-types", "manifest_types", repo_root)
    mp = _load("migration-planner", "migration_planner", repo_root)
    lg = _load("dmt-logging", "dmt_logging", repo_root)

    nodes = audit_nodes(audit_schema, repo_root=repo_root)
    _ensure_audit_tables(connection, dialect, audit_schema, nodes, repo_root)
    audit_rel = dialect.relation(nodes[0])
    lock_rel = dialect.relation(nodes[1])

    project_name = _get(plan, "project_name")
    target_name = _get(plan, "target_name")
    lock_name = _lock_name(project_name, target_name)
    invocation_id = str(uuid.uuid4())
    holder = "%s@%s" % (getpass.getuser(), socket.gethostname())

    if break_lock:
        connection.execute(
            "DELETE FROM %s WHERE %s = ?"
            % (lock_rel, dialect.quote_identifier("lock_name")),
            [lock_name])

    connection.execute(
        "INSERT INTO %s (%s) VALUES (?, ?, ?, ?)"
        % (lock_rel, _cols(dialect, ["lock_name", "invocation_id",
                                     "holder", "acquired_at"])),
        [lock_name, invocation_id, holder, _now()])
    rows = connection.query(
        "SELECT %s FROM %s WHERE %s = ? ORDER BY %s"
        % (_cols(dialect, ["invocation_id", "holder", "acquired_at"]),
           lock_rel, dialect.quote_identifier("lock_name"),
           _cols(dialect, ["acquired_at", "invocation_id"])),
        [lock_name])
    first = rows[0]
    delete_own = ("DELETE FROM %s WHERE %s = ? AND %s = ?"
                  % (lock_rel, dialect.quote_identifier("lock_name"),
                     dialect.quote_identifier("invocation_id")))
    if _get(first, "invocation_id") != invocation_id:
        connection.execute(delete_own, [lock_name, invocation_id])
        raise LockHeld(_get(first, "holder"), _get(first, "acquired_at"))

    try:
        started = _now()
        connection.execute(
            "INSERT INTO %s (%s) VALUES (?, ?, ?, ?, ?)"
            % (audit_rel, _cols(dialect, ["invocation_id", "project_name",
                                          "target_name", "status",
                                          "started_at"])),
            [invocation_id, project_name, target_name, "running", started])

        results = [StepResult(index=_get(s, "index"), kind=_get(s, "kind"),
                              unique_id=_get(s, "unique_id"),
                              sql=_get(s, "sql"), status="skipped")
                   for s in steps]
        done_at = {}
        pos = 0
        for group in mp.group_steps(steps):
            pos += len(_get(group, "steps"))
            done_at[pos - 1] = group

        transactional = _get(_get(dialect, "capabilities"), "transactional_ddl")
        failed = False
        if transactional:
            connection.begin()
        try:
            for sql in hooks_start or []:
                connection.execute(sql)
            for i, result in enumerate(results):
                lg.log("debug", "apply.step.start",
                       "step %s: %s" % (result.index,
                                        _get(steps[i], "description")),
                       invocation_id=invocation_id,
                       index=result.index, kind=result.kind)
                before = time.monotonic()
                try:
                    connection.execute(result.sql)
                except Exception as exc:
                    result.duration_ms = int((time.monotonic() - before) * 1000)
                    result.status = "error"
                    result.message = str(exc)
                    lg.log("info", "apply.step.error",
                           "step %s failed: %s" % (result.index, exc),
                           invocation_id=invocation_id,
                           index=result.index, kind=result.kind)
                    raise
                result.duration_ms = int((time.monotonic() - before) * 1000)
                result.status = "success"
                if i in done_at:
                    group = done_at[i]
                    lg.log("info", "apply.step.done",
                           _get(group, "description"),
                           invocation_id=invocation_id,
                           index=_get(group, "first"),
                           last=_get(group, "last"),
                           label=_get(group, "label"),
                           kind=_get(group, "kind"))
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
        status = "error" if failed else "success"
        succeeded = sum(1 for r in results if r.status == "success")
        manifest_json = None if failed else json.dumps(
            mt.manifest_to_dict(manifest))
        connection.execute(
            "UPDATE %s SET %s = ?, %s = ?, %s = ?, %s = ?, %s = ?, %s = ? "
            "WHERE %s = ?"
            % (audit_rel,
               dialect.quote_identifier("status"),
               dialect.quote_identifier("finished_at"),
               dialect.quote_identifier("steps_total"),
               dialect.quote_identifier("steps_succeeded"),
               dialect.quote_identifier("dmt_version"),
               dialect.quote_identifier("manifest_json"),
               dialect.quote_identifier("invocation_id")),
            [status, finished, len(results), succeeded, mt.dmt_version(),
             manifest_json, invocation_id])
        return ApplyResult(invocation_id=invocation_id, status=status,
                           started_at=_iso(started), finished_at=_iso(finished),
                           steps=results)
    finally:
        connection.execute(delete_own, [lock_name, invocation_id])


# ---------------------------------------------------------------------------
# read_previous / release_lock
# ---------------------------------------------------------------------------

def read_previous(connection, dialect, audit_schema, project_name, target_name,
                  *, repo_root=None):
    mt = _load("manifest-types", "manifest_types", repo_root)
    audit_rel = dialect.relation(audit_nodes(audit_schema, repo_root=repo_root)[0])
    sql = ("SELECT %s FROM %s WHERE %s = ? AND %s = ? AND %s = ? "
           "ORDER BY %s DESC"
           % (dialect.quote_identifier("manifest_json"), audit_rel,
              dialect.quote_identifier("project_name"),
              dialect.quote_identifier("target_name"),
              dialect.quote_identifier("status"),
              dialect.quote_identifier("finished_at")))
    try:
        rows = connection.query(dialect.limit_query(sql, 1),
                                [project_name, target_name, "success"])
    except Exception:
        return None
    if not rows:
        return None
    return mt.manifest_from_dict(json.loads(_get(rows[0], "manifest_json")))


def release_lock(connection, dialect, audit_schema, project_name, target_name,
                 *, repo_root=None):
    lock_rel = dialect.relation(audit_nodes(audit_schema, repo_root=repo_root)[1])
    lock_name = _lock_name(project_name, target_name)
    where = "WHERE %s = ?" % dialect.quote_identifier("lock_name")
    rows = connection.query(
        "SELECT %s FROM %s %s"
        % (dialect.quote_identifier("invocation_id"), lock_rel, where),
        [lock_name])
    connection.execute("DELETE FROM %s %s" % (lock_rel, where), [lock_name])
    return len(rows)
