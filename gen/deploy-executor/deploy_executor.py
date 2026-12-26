"""Deploy executor: applies a migration plan to a target safely."""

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
            return None
        d = parent


def _load(name, slug, repo_root):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, name + ".py")
    if os.path.isfile(flat):
        path = os.path.realpath(flat)
        search = None
    else:
        path = os.path.realpath(os.path.join(base, name, "__init__.py"))
        search = [os.path.dirname(path)]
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
        super().__init__(
            f"deploy lock is held by {holder} since {acquired_at}")
        self.holder = holder
        self.acquired_at = acquired_at


@dataclasses.dataclass
class StepResult:
    index: int = 0
    kind: str = None
    unique_id: str = None
    sql: str = ""
    status: str = "skipped"
    message: str = ""
    duration_ms: int = 0


@dataclasses.dataclass
class ApplyResult:
    invocation_id: str = None
    status: str = None
    started_at: str = None
    finished_at: str = None
    steps: list = dataclasses.field(default_factory=list)


# ---------------------------------------------------------------------------
# Audit tables
# ---------------------------------------------------------------------------

def audit_nodes(audit_schema, *, repo_root=None):
    mt = _load("manifest_types", "manifest-types", repo_root)

    def col(name, type_, nullable=True):
        return mt.Column(name=name, type=type_, nullable=nullable)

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
        primary_key=mt.KeyConstraint(name="pk_dmt_audit",
                                     columns=["invocation_id"]),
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


def _ensure_audit_tables(connection, dialect, audit_schema, nodes, repo_root):
    dc = _load("dialect_core", "dialect-core", repo_root)
    queries = dialect.introspection_queries([audit_schema])
    if "schemas" in queries:
        rows = connection.query(queries["schemas"])
        names = {_get(r, "schema_name") for r in rows}
        needed = (audit_schema not in names
                  and dialect.fold_identifier(audit_schema) not in names)
    else:
        needed = True
    if needed:
        for sql in dialect.create_schema(audit_schema):
            connection.execute(sql)
    rows = connection.query(queries["tables"])
    present = {str(_get(r, "table_name")).lower() for r in rows}
    for node in nodes:
        if node.name.lower() in present:
            continue
        resolved = dc.resolve_enforcement(node, _get(dialect, "capabilities"))
        modes = _get(resolved, "modes")
        for sql in dialect.create_table(node, modes):
            connection.execute(sql)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(dt):
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _refusal_message(steps):
    runs = []
    current = None
    for step in steps:
        if _get(step, "classification") != "destructive":
            current = None
            continue
        index = _get(step, "index")
        description = _get(step, "description")
        unique_id = _get(step, "unique_id")
        if (current is not None and current[2] == description
                and current[3] == unique_id):
            current[1] = index
        else:
            current = [index, index, description, unique_id]
            runs.append(current)
    lines = ["plan has destructive changes and allow_destructive is false:"]
    for first, last, description, _ in runs:
        label = f"[{first}]" if first == last else f"[{first}-{last}]"
        lines.append(f"{label} {description}")
    return "\n".join(lines)


def _error_text(exc):
    message = getattr(exc, "message", None)
    if isinstance(message, str):
        return message
    return str(exc)


def _run_hooks(connection, statements):
    try:
        for sql in statements or []:
            connection.execute(sql)
    except Exception:
        return False
    return True


def _run_step(connection, step, ctx):
    log = ctx["log"]
    inv = ctx["invocation_id"]
    index = _get(step, "index")
    kind = _get(step, "kind")
    sql = _get(step, "sql")
    log("debug", "apply.step.start", f"step {index} start",
        invocation_id=inv, index=index, kind=kind)
    before = time.monotonic()
    try:
        connection.execute(sql)
    except Exception as exc:
        duration = int((time.monotonic() - before) * 1000)
        text = _error_text(exc)
        log("info", "apply.step.error", f"step {index} failed: {text}",
            invocation_id=inv, index=index, kind=kind)
        return StepResult(index=index, kind=kind,
                          unique_id=_get(step, "unique_id"), sql=sql,
                          status="error", message=text, duration_ms=duration)
    duration = int((time.monotonic() - before) * 1000)
    group = ctx["groups_by_last"].get(index)
    if group is not None:
        log("info", "apply.step.done", _get(group, "description"),
            invocation_id=inv, index=_get(group, "first"),
            last=_get(group, "last"), label=_get(group, "label"),
            kind=_get(group, "kind"))
    return StepResult(index=index, kind=kind,
                      unique_id=_get(step, "unique_id"), sql=sql,
                      status="success", message="", duration_ms=duration)


def _skipped(step):
    return StepResult(index=_get(step, "index"), kind=_get(step, "kind"),
                      unique_id=_get(step, "unique_id"),
                      sql=_get(step, "sql"), status="skipped", message="",
                      duration_ms=0)


def _run_main(connection, steps, hooks_start, hooks_end, transactional,
              results, ctx):
    if transactional:
        connection.begin()
    ok = _run_hooks(connection, hooks_start)
    executed = []
    if ok:
        for step in steps:
            result = _run_step(connection, step, ctx)
            results[result.index] = result
            executed.append(result)
            if result.status == "error":
                ok = False
                break
    if ok:
        ok = _run_hooks(connection, hooks_end)
    if transactional:
        if ok:
            connection.commit()
        else:
            connection.rollback()
            for result in executed:
                if result.status == "success":
                    result.status = "rolled_back"
    return ok


def _run_validate(connection, groups, transactional, results, ctx):
    for group in groups:
        if transactional:
            connection.begin()
        ok = True
        executed = []
        for step in _get(group, "steps"):
            result = _run_step(connection, step, ctx)
            results[result.index] = result
            executed.append(result)
            if result.status == "error":
                ok = False
                break
        if transactional:
            if ok:
                connection.commit()
            else:
                connection.rollback()
                for result in executed:
                    if result.status == "success":
                        result.status = "rolled_back"


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------

def apply(plan, connection, dialect, *, manifest, audit_schema,
          allow_destructive=False, hooks_start=None, hooks_end=None,
          break_lock=False, repo_root=None):
    steps = sorted(_get(plan, "steps"), key=lambda s: _get(s, "index"))
    if _get(plan, "has_destructive") and not allow_destructive:
        raise PolicyRefused(_refusal_message(steps))

    mt = _load("manifest_types", "manifest-types", repo_root)
    mp = _load("migration_planner", "migration-planner", repo_root)
    dl = _load("dmt_logging", "dmt-logging", repo_root)

    invocation_id = str(uuid.uuid4())
    started = _now()

    nodes = audit_nodes(audit_schema, repo_root=repo_root)
    _ensure_audit_tables(connection, dialect, audit_schema, nodes, repo_root)
    audit_rel = dialect.relation(nodes[0])
    lock_rel = dialect.relation(nodes[1])

    project_name = _get(plan, "project_name")
    target_name = _get(plan, "target_name")
    lock_name = f"{project_name}/{target_name}"
    holder = f"{getpass.getuser()}@{socket.gethostname()}"

    if break_lock:
        connection.execute(f"DELETE FROM {lock_rel} WHERE lock_name = ?",
                           [lock_name])
    connection.execute(
        f"INSERT INTO {lock_rel} (lock_name, invocation_id, holder, "
        f"acquired_at) VALUES (?, ?, ?, ?)",
        [lock_name, invocation_id, holder, _now()])
    rows = connection.query(
        f"SELECT lock_name, invocation_id, holder, acquired_at "
        f"FROM {lock_rel} WHERE lock_name = ? "
        f"ORDER BY acquired_at, invocation_id",
        [lock_name])
    first = rows[0]
    if _get(first, "invocation_id") != invocation_id:
        connection.execute(
            f"DELETE FROM {lock_rel} WHERE lock_name = ? "
            f"AND invocation_id = ?",
            [lock_name, invocation_id])
        raise LockHeld(_get(first, "holder"), _get(first, "acquired_at"))

    try:
        connection.execute(
            f"INSERT INTO {audit_rel} (invocation_id, project_name, "
            f"target_name, status, started_at) VALUES (?, ?, ?, ?, ?)",
            [invocation_id, project_name, target_name, "running", started])

        groups = mp.group_steps(steps)
        ctx = {
            "log": dl.log,
            "invocation_id": invocation_id,
            "groups_by_last": {_get(g, "last"): g for g in groups},
        }
        transactional = _get(_get(dialect, "capabilities"),
                              "transactional_ddl")

        results = {_get(s, "index"): _skipped(s) for s in steps}
        main_steps = [s for s in steps if _get(s, "phase") != "validate"]
        validate_groups = [
            g for g in groups
            if _get(_get(g, "steps")[0], "phase") == "validate"
        ]

        ok = _run_main(connection, main_steps, hooks_start, hooks_end,
                       transactional, results, ctx)
        if ok:
            _run_validate(connection, validate_groups, transactional,
                          results, ctx)

        step_results = [results[_get(s, "index")] for s in steps]
        if not ok:
            status = "error"
        elif all(r.status == "success" for r in step_results):
            status = "success"
        else:
            status = "partial"

        finished = _now()
        succeeded = sum(1 for r in step_results if r.status == "success")
        manifest_json = None
        if status != "error":
            manifest_json = json.dumps(mt.manifest_to_dict(manifest))
        connection.execute(
            f"UPDATE {audit_rel} SET status = ?, finished_at = ?, "
            f"steps_total = ?, steps_succeeded = ?, dmt_version = ?, "
            f"manifest_json = ? WHERE invocation_id = ?",
            [status, finished, len(step_results), succeeded,
             mt.dmt_version(), manifest_json, invocation_id])
    finally:
        connection.execute(
            f"DELETE FROM {lock_rel} WHERE lock_name = ? "
            f"AND invocation_id = ?",
            [lock_name, invocation_id])

    return ApplyResult(invocation_id=invocation_id, status=status,
                       started_at=_iso(started), finished_at=_iso(finished),
                       steps=step_results)


# ---------------------------------------------------------------------------
# read_previous / release_lock
# ---------------------------------------------------------------------------

def read_previous(connection, dialect, audit_schema, project_name,
                  target_name, *, repo_root=None):
    mt = _load("manifest_types", "manifest-types", repo_root)
    node = audit_nodes(audit_schema, repo_root=repo_root)[0]
    rel = dialect.relation(node)
    sql = dialect.limit_query(
        f"SELECT manifest_json, finished_at FROM {rel} "
        f"WHERE project_name = ? AND target_name = ? "
        f"AND status IN (?, ?) ORDER BY finished_at DESC",
        1)
    try:
        rows = connection.query(
            sql, [project_name, target_name, "success", "partial"])
    except Exception:
        return None
    if not rows:
        return None
    return mt.manifest_from_dict(json.loads(_get(rows[0], "manifest_json")))


def release_lock(connection, dialect, audit_schema, project_name,
                 target_name, *, repo_root=None):
    node = audit_nodes(audit_schema, repo_root=repo_root)[1]
    rel = dialect.relation(node)
    lock_name = f"{project_name}/{target_name}"
    rows = connection.query(
        f"SELECT invocation_id FROM {rel} WHERE lock_name = ?", [lock_name])
    connection.execute(f"DELETE FROM {rel} WHERE lock_name = ?", [lock_name])
    return len(rows)
