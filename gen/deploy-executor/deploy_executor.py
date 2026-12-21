"""Deploy executor: applies a migration plan to a target safely.

Gates destructive plans, keeps the audit tables and the per-project deploy
lock, runs hooks and steps (transactionally where the platform supports
transactional DDL), runs deferred validations afterwards, records every
apply in ``dmt_audit`` and reports each step's outcome.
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


# --------------------------------------------------------------------------
# Dependency loading
# --------------------------------------------------------------------------

def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen" and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return os.path.dirname(path)


def _load(module_name, slug, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, module_name + ".py")
    if not os.path.isfile(path):
        path = os.path.join(base, module_name, "__init__.py")
    path = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name)


# --------------------------------------------------------------------------
# Public types
# --------------------------------------------------------------------------

class PolicyRefused(Exception):
    """A destructive plan was refused because allow_destructive is false."""


class LockHeld(Exception):
    """Another apply holds the deploy lock."""

    def __init__(self, holder, acquired_at):
        super().__init__(f"deploy lock held by {holder} since {acquired_at}")
        self.holder = holder
        self.acquired_at = acquired_at


@dataclasses.dataclass
class StepResult:
    index: int
    kind: str
    unique_id: str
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


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _refusal_message(steps):
    runs = []
    run = None
    for step in steps:
        if _get(step, "classification") == "destructive":
            key = (_get(step, "description"), _get(step, "unique_id"))
            if run is not None and run[3] == key:
                run[1] = _get(step, "index")
            else:
                run = [_get(step, "index"), _get(step, "index"), key[0], key]
                runs.append(run)
        else:
            run = None
    lines = []
    for first, last, description, _key in runs:
        if first == last:
            lines.append(f"[{first}] {description}")
        else:
            lines.append(f"[{first}-{last}] {description}")
    return ("plan has destructive changes and allow_destructive is false:\n"
            + "\n".join(lines))


def _lock_name(project_name, target_name):
    return f"{project_name}/{target_name}"


def _ensure_audit_tables(connection, dialect, audit_schema, repo_root):
    dc = _load("dialect_core", "dialect-core", repo_root)
    for sql in dialect.create_schema(audit_schema):
        connection.execute(sql)
    queries = dialect.introspection_queries([audit_schema])
    rows = connection.query(_get(queries, "tables"))
    present = {str(_get(row, "table_name")).lower() for row in rows}
    nodes = audit_nodes(audit_schema, repo_root=repo_root)
    for node in nodes:
        if node.name not in present:
            resolved = dc.resolve_enforcement(node, dialect.capabilities)
            for sql in dialect.create_table(node, _get(resolved, "modes")):
                connection.execute(sql)
    return nodes


# --------------------------------------------------------------------------
# Library
# --------------------------------------------------------------------------

def audit_nodes(audit_schema, *, repo_root=None):
    mt = _load("manifest_types", "manifest-types", repo_root)

    def col(name, type_text, nullable=True):
        return mt.Column(name=name, type=type_text, nullable=nullable)

    audit = mt.Node(
        unique_id=f"table.{audit_schema}.dmt_audit",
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
        unique_id=f"table.{audit_schema}.dmt_deploy_lock",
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
    steps = sorted(_get(plan, "steps"), key=lambda s: _get(s, "index"))
    if _get(plan, "has_destructive") and not allow_destructive:
        raise PolicyRefused(_refusal_message(steps))

    mt = _load("manifest_types", "manifest-types", repo_root)
    mp = _load("migration_planner", "migration-planner", repo_root)
    lg = _load("dmt_logging", "dmt-logging", repo_root)

    invocation_id = str(uuid.uuid4())
    started = _now()

    nodes = _ensure_audit_tables(connection, dialect, audit_schema, repo_root)
    audit_rel = dialect.relation(nodes[0])
    lock_rel = dialect.relation(nodes[1])
    q = dialect.quote_identifier

    project_name = _get(plan, "project_name")
    target_name = _get(plan, "target_name")
    lock_name = _lock_name(project_name, target_name)
    holder = f"{getpass.getuser()}@{socket.gethostname()}"

    # Lock protocol (R-EXEC-003).
    if break_lock:
        connection.execute(
            f"DELETE FROM {lock_rel} WHERE {q('lock_name')} = ?", [lock_name])
    connection.execute(
        f"INSERT INTO {lock_rel} ({q('lock_name')}, {q('invocation_id')}, "
        f"{q('holder')}, {q('acquired_at')}) VALUES (?, ?, ?, ?)",
        [lock_name, invocation_id, holder, _now()])
    rows = connection.query(
        f"SELECT {q('invocation_id')}, {q('holder')}, {q('acquired_at')} "
        f"FROM {lock_rel} WHERE {q('lock_name')} = ? "
        f"ORDER BY {q('acquired_at')}, {q('invocation_id')}",
        [lock_name])
    delete_own_lock = (
        f"DELETE FROM {lock_rel} WHERE {q('lock_name')} = ? "
        f"AND {q('invocation_id')} = ?")
    first = rows[0]
    if _get(first, "invocation_id") != invocation_id:
        connection.execute(delete_own_lock, [lock_name, invocation_id])
        raise LockHeld(_get(first, "holder"), _get(first, "acquired_at"))

    try:
        connection.execute(
            f"INSERT INTO {audit_rel} ({q('invocation_id')}, {q('project_name')}, "
            f"{q('target_name')}, {q('status')}, {q('started_at')}) "
            f"VALUES (?, ?, ?, ?, ?)",
            [invocation_id, project_name, target_name, "running", started])

        results = [
            StepResult(index=_get(s, "index"), kind=_get(s, "kind"),
                       unique_id=_get(s, "unique_id"), sql=_get(s, "sql"),
                       status="skipped")
            for s in steps
        ]
        by_index = {r.index: r for r in results}
        groups = mp.group_steps(steps)
        group_of = {}
        for group in groups:
            for s in _get(group, "steps"):
                group_of[_get(s, "index")] = group
        transactional = _get(dialect.capabilities, "transactional_ddl")

        def run_step(step):
            index = _get(step, "index")
            kind = _get(step, "kind")
            result = by_index[index]
            lg.log("debug", "apply.step.start", f"step {index} start",
                   invocation_id=invocation_id, index=index, kind=kind)
            before = time.monotonic()
            try:
                connection.execute(_get(step, "sql"))
            except Exception as exc:
                result.duration_ms = int((time.monotonic() - before) * 1000)
                result.status = "error"
                result.message = str(exc)
                lg.log("info", "apply.step.error", f"step {index} failed: {exc}",
                       invocation_id=invocation_id, index=index, kind=kind)
                raise
            result.duration_ms = int((time.monotonic() - before) * 1000)
            result.status = "success"
            group = group_of[index]
            if _get(group, "last") == index:
                lg.log("info", "apply.step.done", _get(group, "description"),
                       invocation_id=invocation_id, index=_get(group, "first"),
                       last=_get(group, "last"), label=_get(group, "label"),
                       kind=_get(group, "kind"))

        main_steps = [s for s in steps if _get(s, "phase") != "validate"]
        main_ok = True
        if transactional:
            connection.begin()
        try:
            for sql in hooks_start or []:
                connection.execute(sql)
            for step in main_steps:
                run_step(step)
            for sql in hooks_end or []:
                connection.execute(sql)
            if transactional:
                connection.commit()
        except Exception:
            main_ok = False
            if transactional:
                connection.rollback()
                for r in results:
                    if r.status == "success":
                        r.status = "rolled_back"

        validate_ok = True
        if main_ok:
            for group in groups:
                group_steps = _get(group, "steps")
                if _get(group_steps[0], "phase") != "validate":
                    continue
                if transactional:
                    connection.begin()
                try:
                    for step in group_steps:
                        run_step(step)
                    if transactional:
                        connection.commit()
                except Exception:
                    validate_ok = False
                    if transactional:
                        connection.rollback()
                        for s in group_steps:
                            r = by_index[_get(s, "index")]
                            if r.status == "success":
                                r.status = "rolled_back"

        if not main_ok:
            status = "error"
        elif validate_ok:
            status = "success"
        else:
            status = "partial"

        finished = _now()
        succeeded = sum(1 for r in results if r.status == "success")
        manifest_json = None if status == "error" else json.dumps(
            mt.manifest_to_dict(manifest))
        connection.execute(
            f"UPDATE {audit_rel} SET {q('status')} = ?, {q('finished_at')} = ?, "
            f"{q('steps_total')} = ?, {q('steps_succeeded')} = ?, "
            f"{q('dmt_version')} = ?, {q('manifest_json')} = ? "
            f"WHERE {q('invocation_id')} = ?",
            [status, finished, len(results), succeeded, mt.dmt_version(),
             manifest_json, invocation_id])
    finally:
        connection.execute(delete_own_lock, [lock_name, invocation_id])

    return ApplyResult(invocation_id=invocation_id, status=status,
                       started_at=_iso(started), finished_at=_iso(finished),
                       steps=results)


def read_previous(connection, dialect, audit_schema, project_name, target_name,
                  *, repo_root=None):
    mt = _load("manifest_types", "manifest-types", repo_root)
    node = audit_nodes(audit_schema, repo_root=repo_root)[0]
    q = dialect.quote_identifier
    sql = (
        f"SELECT {q('manifest_json')} FROM {dialect.relation(node)} "
        f"WHERE {q('project_name')} = ? AND {q('target_name')} = ? "
        f"AND {q('status')} IN (?, ?) ORDER BY {q('finished_at')} DESC")
    try:
        rows = connection.query(dialect.limit_query(sql, 1),
                                [project_name, target_name, "success", "partial"])
    except Exception:
        return None
    if not rows:
        return None
    return mt.manifest_from_dict(json.loads(_get(rows[0], "manifest_json")))


def release_lock(connection, dialect, audit_schema, project_name, target_name,
                 *, repo_root=None):
    node = audit_nodes(audit_schema, repo_root=repo_root)[1]
    rel = dialect.relation(node)
    q = dialect.quote_identifier
    lock_name = _lock_name(project_name, target_name)
    rows = connection.query(
        f"SELECT {q('invocation_id')} FROM {rel} WHERE {q('lock_name')} = ?",
        [lock_name])
    connection.execute(f"DELETE FROM {rel} WHERE {q('lock_name')} = ?", [lock_name])
    return len(rows)
