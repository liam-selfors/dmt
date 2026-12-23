"""Deploy executor: applies a migration plan to a target safely.

Destructive gating, audit tables, the per-project deploy lock, hooks,
transactional and sequential execution, step results, reading the previous
manifest and breaking a stale lock.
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
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _dep_dir(repo_root, slug):
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            return cand
    return os.path.join(_tool_root(), "gen", slug)


def _load(repo_root, slug, modname):
    d = _dep_dir(repo_root, slug)
    pkg_init = os.path.join(d, modname, "__init__.py")
    is_pkg = os.path.isfile(pkg_init)
    path = os.path.realpath(pkg_init if is_pkg else os.path.join(d, modname + ".py"))
    existing = sys.modules.get(modname)
    if existing is not None and os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None,
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

class PolicyRefused(Exception):
    pass


class LockHeld(Exception):
    def __init__(self, holder, acquired_at):
        super().__init__("deploy lock is held by %s since %s" % (holder, acquired_at))
        self.holder = holder
        self.acquired_at = acquired_at


@dataclasses.dataclass
class StepResult:
    index: int
    kind: str
    unique_id: str
    sql: str
    status: str
    message: str
    duration_ms: int


@dataclasses.dataclass
class ApplyResult:
    invocation_id: str
    status: str
    started_at: str
    finished_at: str
    steps: list


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dZ" % (dt.microsecond // 1000)


def _refusal_message(steps):
    runs = []
    prev = None
    for s in steps:
        key = None
        if _get(s, "classification") == "destructive":
            key = (_get(s, "description"), _get(s, "unique_id"))
        idx = _get(s, "index")
        if key is not None and key == prev:
            runs[-1][1] = idx
        elif key is not None:
            runs.append([idx, idx, key[0]])
        prev = key
    lines = ["plan has destructive changes and allow_destructive is false:"]
    for first, last, desc in runs:
        label = "[%s]" % first if first == last else "[%s-%s]" % (first, last)
        lines.append("%s %s" % (label, desc))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Audit tables
# ---------------------------------------------------------------------------

def audit_nodes(audit_schema, *, repo_root=None):
    mt = _load(repo_root, "manifest-types", "manifest_types")
    C = mt.Column

    audit = mt.Node(
        unique_id="table.%s.dmt_audit" % audit_schema,
        resource_type="table",
        name="dmt_audit",
        schema=audit_schema,
        columns=[
            C(name="invocation_id", type="string(36)", nullable=False),
            C(name="project_name", type="string(256)"),
            C(name="target_name", type="string(256)"),
            C(name="status", type="string(16)"),
            C(name="started_at", type="timestamp_tz"),
            C(name="finished_at", type="timestamp_tz"),
            C(name="dmt_version", type="string(32)"),
            C(name="steps_total", type="integer"),
            C(name="steps_succeeded", type="integer"),
            C(name="manifest_json", type="string"),
        ],
        primary_key=mt.KeyConstraint(name="pk_dmt_audit", columns=["invocation_id"]),
    )
    lock = mt.Node(
        unique_id="table.%s.dmt_deploy_lock" % audit_schema,
        resource_type="table",
        name="dmt_deploy_lock",
        schema=audit_schema,
        columns=[
            C(name="lock_name", type="string(512)", nullable=False),
            C(name="invocation_id", type="string(36)", nullable=False),
            C(name="holder", type="string(256)"),
            C(name="acquired_at", type="timestamp_tz", nullable=False),
        ],
    )
    return [audit, lock]


def _ensure_audit_tables(connection, dialect, audit_schema, nodes, repo_root):
    dc = _load(repo_root, "dialect-core", "dialect_core")
    for sql in dialect.create_schema(audit_schema):
        connection.execute(sql)
    queries = dialect.introspection_queries([audit_schema])
    rows = connection.query(_get(queries, "tables"))
    present = {str(_get(r, "table_name")).lower() for r in rows}
    capabilities = _get(dialect, "capabilities")
    for node in nodes:
        if node.name.lower() not in present:
            resolved = dc.resolve_enforcement(node, capabilities)
            for sql in dialect.create_table(node, _get(resolved, "modes")):
                connection.execute(sql)


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------

def apply(plan, connection, dialect, *, manifest, audit_schema, allow_destructive=False,
          hooks_start=None, hooks_end=None, break_lock=False, repo_root=None):
    steps = sorted(_get(plan, "steps") or [], key=lambda s: _get(s, "index"))

    if _get(plan, "has_destructive") and not allow_destructive:
        raise PolicyRefused(_refusal_message(steps))

    mp = _load(repo_root, "migration-planner", "migration_planner")
    mt = _load(repo_root, "manifest-types", "manifest_types")
    lg = _load(repo_root, "dmt-logging", "dmt_logging")

    invocation_id = str(uuid.uuid4())
    started = _now()
    project_name = _get(plan, "project_name")
    target_name = _get(plan, "target_name")

    nodes = audit_nodes(audit_schema, repo_root=repo_root)
    _ensure_audit_tables(connection, dialect, audit_schema, nodes, repo_root)
    audit_rel = dialect.relation(nodes[0])
    lock_rel = dialect.relation(nodes[1])

    # Lock protocol (R-EXEC-003).
    lock_name = "%s/%s" % (project_name, target_name)
    holder = "%s@%s" % (getpass.getuser(), socket.gethostname())
    if break_lock:
        connection.execute("DELETE FROM %s WHERE lock_name = ?" % lock_rel, [lock_name])
    connection.execute(
        "INSERT INTO %s (lock_name, invocation_id, holder, acquired_at) VALUES (?, ?, ?, ?)" % lock_rel,
        [lock_name, invocation_id, holder, _now()],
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

        tx = bool(_get(_get(dialect, "capabilities"), "transactional_ddl"))
        results = {}

        def run_step(step):
            idx = _get(step, "index")
            kind = _get(step, "kind")
            sql = _get(step, "sql")
            lg.log("debug", "apply.step.start", "", index=idx, kind=kind,
                   invocation_id=invocation_id)
            before = time.monotonic()
            try:
                connection.execute(sql)
            except Exception as e:  # noqa: BLE001
                duration = int((time.monotonic() - before) * 1000)
                msg = str(getattr(e, "message", e))
                results[idx] = StepResult(idx, kind, _get(step, "unique_id"), sql,
                                          "error", msg, duration)
                lg.log("info", "apply.step.error", "step %s failed: %s" % (idx, msg),
                       index=idx, kind=kind, invocation_id=invocation_id)
                return False
            duration = int((time.monotonic() - before) * 1000)
            results[idx] = StepResult(idx, kind, _get(step, "unique_id"), sql,
                                      "success", "", duration)
            return True

        def run_group(group, executed):
            for step in _get(group, "steps"):
                if not run_step(step):
                    return False
                executed.append(_get(step, "index"))
            lg.log("info", "apply.step.done", _get(group, "description"),
                   index=_get(group, "first"), last=_get(group, "last"),
                   label=_get(group, "label"), kind=_get(group, "kind"),
                   invocation_id=invocation_id)
            return True

        def run_hooks(statements):
            try:
                for sql in statements or []:
                    connection.execute(sql)
            except Exception:  # noqa: BLE001
                return False
            return True

        def roll_back(executed):
            connection.rollback()
            for idx in executed:
                results[idx].status = "rolled_back"

        main_steps = [s for s in steps if _get(s, "phase") != "validate"]
        validate_steps = [s for s in steps if _get(s, "phase") == "validate"]

        # Main phase (R-EXEC-004).
        executed = []
        if tx:
            connection.begin()
        ok = run_hooks(hooks_start)
        if ok:
            for group in mp.group_steps(main_steps):
                ok = run_group(group, executed)
                if not ok:
                    break
        if ok:
            ok = run_hooks(hooks_end)
        if tx:
            if ok:
                connection.commit()
            else:
                roll_back(executed)

        # Validate phase (R-EXEC-009).
        if ok:
            for group in mp.group_steps(validate_steps):
                g_executed = []
                if tx:
                    connection.begin()
                g_ok = run_group(group, g_executed)
                if tx:
                    if g_ok:
                        connection.commit()
                    else:
                        roll_back(g_executed)

        step_results = []
        for s in steps:
            idx = _get(s, "index")
            r = results.get(idx)
            if r is None:
                r = StepResult(idx, _get(s, "kind"), _get(s, "unique_id"), _get(s, "sql"),
                               "skipped", "", 0)
            step_results.append(r)

        succeeded = sum(1 for r in step_results if r.status == "success")
        if not ok:
            status = "error"
        elif succeeded < len(step_results):
            status = "partial"
        else:
            status = "success"

        finished = _now()
        manifest_json = None
        if status != "error":
            manifest_json = json.dumps(mt.manifest_to_dict(manifest))
        connection.execute(
            "UPDATE %s SET status = ?, finished_at = ?, steps_total = ?, steps_succeeded = ?, "
            "dmt_version = ?, manifest_json = ? WHERE invocation_id = ?" % audit_rel,
            [status, finished, len(step_results), succeeded, mt.dmt_version(),
             manifest_json, invocation_id],
        )
    finally:
        connection.execute(
            "DELETE FROM %s WHERE lock_name = ? AND invocation_id = ?" % lock_rel,
            [lock_name, invocation_id],
        )

    return ApplyResult(invocation_id, status, _iso(started), _iso(finished), step_results)


# ---------------------------------------------------------------------------
# read_previous / release_lock
# ---------------------------------------------------------------------------

def read_previous(connection, dialect, audit_schema, project_name, target_name, *, repo_root=None):
    mt = _load(repo_root, "manifest-types", "manifest_types")
    rel = dialect.relation(audit_nodes(audit_schema, repo_root=repo_root)[0])
    sql = dialect.limit_query(
        "SELECT manifest_json FROM %s WHERE project_name = ? AND target_name = ? "
        "AND status IN (?, ?) ORDER BY finished_at DESC" % rel,
        1,
    )
    try:
        rows = connection.query(sql, [project_name, target_name, "success", "partial"])
    except Exception:  # noqa: BLE001
        return None
    if not rows:
        return None
    return mt.manifest_from_dict(json.loads(_get(rows[0], "manifest_json")))


def release_lock(connection, dialect, audit_schema, project_name, target_name, *, repo_root=None):
    rel = dialect.relation(audit_nodes(audit_schema, repo_root=repo_root)[1])
    lock_name = "%s/%s" % (project_name, target_name)
    rows = connection.query(
        "SELECT COUNT(*) AS dmt_count FROM %s WHERE lock_name = ?" % rel, [lock_name]
    )
    count = int(_get(rows[0], "dmt_count"))
    connection.execute("DELETE FROM %s WHERE lock_name = ?" % rel, [lock_name])
    return count
