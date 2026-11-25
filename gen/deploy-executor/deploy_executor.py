"""Deploy executor: applies a migration plan to a target safely."""

import getpass
import importlib.util
import json
import os
import socket
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List


_SLUGS = {
    "dialect_core": "dialect-core",
    "manifest_types": "manifest-types",
    "dmt_logging": "dmt-logging",
}


def _get(obj, name):
    return obj[name] if isinstance(obj, dict) else getattr(obj, name)


def _tool_root():
    here = os.path.dirname(os.path.realpath(__file__))
    current = here
    while True:
        if os.path.basename(current) == "gen":
            return os.path.dirname(current)
        parent = os.path.dirname(current)
        if parent == current:
            return None
        current = parent


def _load(name, repo_root):
    slug = _SLUGS[name]
    roots = [repo_root] if repo_root else []
    for root in roots + [_tool_root()]:
        base = os.path.join(root, "gen", slug)
        if os.path.isdir(base):
            break
    package_init = os.path.join(base, name, "__init__.py")
    is_package = os.path.isfile(package_init)
    path = os.path.realpath(package_init if is_package else os.path.join(base, name + ".py"))
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        name,
        path,
        submodule_search_locations=[os.path.dirname(path)] if is_package else None,
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class PolicyRefused(Exception):
    pass


class LockHeld(Exception):
    def __init__(self, holder, acquired_at):
        super().__init__("deploy lock held by %s since %s" % (holder, acquired_at))
        self.holder = holder
        self.acquired_at = acquired_at


@dataclass
class StepResult:
    index: int
    kind: str
    unique_id: str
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


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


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
        primary_key=mt.KeyConstraint(name="pk_dmt_audit", columns=["invocation_id"]),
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


def _ensure_audit_tables(connection, dialect, audit_schema, nodes, dc):
    for sql in dialect.create_schema(audit_schema):
        connection.execute(sql)
    tables_sql = dialect.introspection_queries([audit_schema])["tables"]
    present = {str(_get(row, "table_name")).lower() for row in connection.query(tables_sql)}
    for node in nodes:
        if node.name.lower() not in present:
            resolved = dc.resolve_enforcement(node, dialect.capabilities)
            for sql in dialect.create_table(node, _get(resolved, "modes")):
                connection.execute(sql)


def apply(plan, connection, dialect, *, manifest, audit_schema, allow_destructive=False,
          hooks_start=None, hooks_end=None, break_lock=False, repo_root=None):
    steps = sorted(_get(plan, "steps"), key=lambda s: _get(s, "index"))

    if _get(plan, "has_destructive") and not allow_destructive:
        lines = [
            "[%s] %s" % (_get(s, "index"), _get(s, "description"))
            for s in steps
            if _get(s, "classification") == "destructive"
        ]
        raise PolicyRefused(
            "refusing destructive plan without allow_destructive:\n" + "\n".join(lines)
        )

    dc = _load("dialect_core", repo_root)
    mt = _load("manifest_types", repo_root)
    logging_mod = _load("dmt_logging", repo_root)

    invocation_id = str(uuid.uuid4())
    started = datetime.now(timezone.utc)

    nodes = audit_nodes(audit_schema, repo_root=repo_root)
    _ensure_audit_tables(connection, dialect, audit_schema, nodes, dc)
    audit_rel = dialect.relation(nodes[0])
    lock_rel = dialect.relation(nodes[1])

    project_name = _get(plan, "project_name")
    target_name = _get(plan, "target_name")
    lock_name = "%s/%s" % (project_name, target_name)
    holder = "%s@%s" % (getpass.getuser(), socket.gethostname())

    if break_lock:
        connection.execute("DELETE FROM %s WHERE lock_name = ?" % lock_rel, [lock_name])
    connection.execute(
        "INSERT INTO %s (lock_name, invocation_id, holder, acquired_at) VALUES (?, ?, ?, ?)"
        % lock_rel,
        [lock_name, invocation_id, holder, datetime.now(timezone.utc)],
    )
    rows = connection.query(
        "SELECT invocation_id, holder, acquired_at FROM %s WHERE lock_name = ? "
        "ORDER BY acquired_at, invocation_id" % lock_rel,
        [lock_name],
    )
    first = rows[0]
    if _get(first, "invocation_id") != invocation_id:
        connection.execute(
            "DELETE FROM %s WHERE lock_name = ? AND invocation_id = ?" % lock_rel,
            [lock_name, invocation_id],
        )
        raise LockHeld(_get(first, "holder"), _get(first, "acquired_at"))

    try:
        connection.execute(
            "INSERT INTO %s (invocation_id, project_name, target_name, status, started_at) "
            "VALUES (?, ?, ?, ?, ?)" % audit_rel,
            [invocation_id, project_name, target_name, "running", started],
        )

        results = [
            StepResult(
                index=_get(s, "index"),
                kind=_get(s, "kind"),
                unique_id=_get(s, "unique_id"),
                sql=_get(s, "sql"),
                status="skipped",
            )
            for s in steps
        ]
        transactional = dialect.capabilities.transactional_ddl
        failed = False

        if transactional:
            connection.begin()
        try:
            for sql in hooks_start or []:
                connection.execute(sql)
            for step, res in zip(steps, results):
                logging_mod.log(
                    "info", "apply.step.start", _get(step, "description"),
                    index=res.index, kind=res.kind, invocation_id=invocation_id,
                )
                before = time.monotonic()
                try:
                    connection.execute(res.sql)
                except Exception as exc:
                    res.duration_ms = int((time.monotonic() - before) * 1000)
                    res.status = "error"
                    res.message = str(exc)
                    logging_mod.log(
                        "info", "apply.step.error",
                        "step %s failed: %s" % (res.index, exc),
                        index=res.index, kind=res.kind, invocation_id=invocation_id,
                    )
                    raise
                res.duration_ms = int((time.monotonic() - before) * 1000)
                res.status = "success"
                logging_mod.log(
                    "info", "apply.step.done", _get(step, "description"),
                    index=res.index, kind=res.kind, invocation_id=invocation_id,
                )
            for sql in hooks_end or []:
                connection.execute(sql)
            if transactional:
                connection.commit()
        except Exception:
            failed = True
            if transactional:
                connection.rollback()
                for res in results:
                    if res.status == "success":
                        res.status = "rolled_back"

        status = "error" if failed else "success"
        finished = datetime.now(timezone.utc)
        manifest_json = None if failed else json.dumps(mt.manifest_to_dict(manifest))
        connection.execute(
            "UPDATE %s SET status = ?, finished_at = ?, steps_total = ?, steps_succeeded = ?, "
            "dmt_version = ?, manifest_json = ? WHERE invocation_id = ?" % audit_rel,
            [
                status,
                finished,
                len(results),
                sum(1 for r in results if r.status == "success"),
                mt.dmt_version(),
                manifest_json,
                invocation_id,
            ],
        )
    finally:
        connection.execute(
            "DELETE FROM %s WHERE lock_name = ? AND invocation_id = ?" % lock_rel,
            [lock_name, invocation_id],
        )

    return ApplyResult(
        invocation_id=invocation_id,
        status=status,
        started_at=_iso(started),
        finished_at=_iso(finished),
        steps=results,
    )


def read_previous(connection, dialect, audit_schema, project_name, target_name, *, repo_root=None):
    mt = _load("manifest_types", repo_root)
    audit_rel = dialect.relation(audit_nodes(audit_schema, repo_root=repo_root)[0])
    sql = dialect.limit_query(
        "SELECT manifest_json, finished_at FROM %s WHERE project_name = ? AND target_name = ? "
        "AND status = ? ORDER BY finished_at DESC" % audit_rel,
        1,
    )
    try:
        rows = connection.query(sql, [project_name, target_name, "success"])
    except Exception:
        return None
    if not rows:
        return None
    return mt.manifest_from_dict(json.loads(_get(rows[0], "manifest_json")))


def release_lock(connection, dialect, audit_schema, project_name, target_name, *, repo_root=None):
    lock_rel = dialect.relation(audit_nodes(audit_schema, repo_root=repo_root)[1])
    lock_name = "%s/%s" % (project_name, target_name)
    rows = connection.query(
        "SELECT invocation_id FROM %s WHERE lock_name = ?" % lock_rel, [lock_name]
    )
    connection.execute("DELETE FROM %s WHERE lock_name = ?" % lock_rel, [lock_name])
    return len(rows)
