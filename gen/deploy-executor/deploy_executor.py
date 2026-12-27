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
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(repo_root, slug, name):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

class PolicyRefused(Exception):
    pass


class LockHeld(Exception):
    def __init__(self, holder, acquired_at):
        super().__init__(f"deploy lock is held by {holder} since {acquired_at}")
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
    mt = _load(repo_root, "manifest-types", "manifest_types")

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


def _relations(dialect, audit_schema, repo_root):
    audit, lock = audit_nodes(audit_schema, repo_root=repo_root)
    return dialect.relation(audit), dialect.relation(lock)


def _ensure_audit_tables(connection, dialect, audit_schema, repo_root):
    dc = _load(repo_root, "dialect-core", "dialect_core")
    queries = dialect.introspection_queries([audit_schema])
    schemas_sql = queries.get("schemas")
    create = True
    if schemas_sql:
        stored = dialect.stored_name(audit_schema)
        rows = connection.query(schemas_sql)
        create = not any(row.get("schema_name") == stored for row in rows)
    if create:
        for sql in dialect.create_schema(audit_schema):
            connection.execute(sql)
    rows = connection.query(queries["tables"])
    present = {str(row.get("table_name")).lower() for row in rows}
    for node in audit_nodes(audit_schema, repo_root=repo_root):
        if node.name.lower() not in present:
            resolved = dc.resolve_enforcement(node, dialect.capabilities)
            modes = _get(resolved, "modes")
            for sql in dialect.create_table(node, modes):
                connection.execute(sql)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def _refuse(steps):
    runs = []
    prev_destructive = False
    for s in steps:
        if _get(s, "classification") != "destructive":
            prev_destructive = False
            continue
        idx = _get(s, "index")
        key = (_get(s, "description"), _get(s, "unique_id"))
        if prev_destructive and runs[-1][2] == key:
            runs[-1][1] = idx
        else:
            runs.append([idx, idx, key])
        prev_destructive = True
    lines = ["plan has destructive changes and allow_destructive is false:"]
    for first, last, key in runs:
        label = f"[{first}]" if first == last else f"[{first}-{last}]"
        lines.append(f"{label} {key[0]}")
    raise PolicyRefused("\n".join(lines))


# ---------------------------------------------------------------------------
# apply
# ---------------------------------------------------------------------------

def apply(plan, connection, dialect, *, manifest, audit_schema,
          allow_destructive=False, hooks_start=None, hooks_end=None,
          break_lock=False, repo_root=None):
    steps = sorted(_get(plan, "steps"), key=lambda s: _get(s, "index"))
    if _get(plan, "has_destructive") and not allow_destructive:
        _refuse(steps)

    mt = _load(repo_root, "manifest-types", "manifest_types")
    mp = _load(repo_root, "migration-planner", "migration_planner")
    lg = _load(repo_root, "dmt-logging", "dmt_logging")

    invocation_id = str(uuid.uuid4())
    started = _now()
    project_name = _get(plan, "project_name")
    target_name = _get(plan, "target_name")

    _ensure_audit_tables(connection, dialect, audit_schema, repo_root)
    audit_rel, lock_rel = _relations(dialect, audit_schema, repo_root)

    lock_name = f"{project_name}/{target_name}"
    holder = f"{getpass.getuser()}@{socket.gethostname()}"
    if break_lock:
        connection.execute(f"DELETE FROM {lock_rel} WHERE lock_name = ?", [lock_name])
    connection.execute(
        f"INSERT INTO {lock_rel} (lock_name, invocation_id, holder, acquired_at) "
        f"VALUES (?, ?, ?, ?)",
        [lock_name, invocation_id, holder, _now()],
    )
    rows = connection.query(
        f"SELECT invocation_id, holder, acquired_at FROM {lock_rel} "
        f"WHERE lock_name = ? ORDER BY acquired_at, invocation_id",
        [lock_name],
    )
    if rows[0].get("invocation_id") != invocation_id:
        connection.execute(
            f"DELETE FROM {lock_rel} WHERE lock_name = ? AND invocation_id = ?",
            [lock_name, invocation_id],
        )
        raise LockHeld(rows[0].get("holder"), rows[0].get("acquired_at"))

    results = {}
    for s in steps:
        results[_get(s, "index")] = StepResult(
            index=_get(s, "index"), kind=_get(s, "kind"),
            unique_id=_get(s, "unique_id"), sql=_get(s, "sql"),
        )

    done_at = {}
    for g in mp.group_steps(steps):
        done_at[_get(g, "last")] = g

    def run_step(s):
        idx = _get(s, "index")
        kind = _get(s, "kind")
        res = results[idx]
        lg.log("debug", "apply.step.start", _get(s, "description"),
               invocation_id=invocation_id, index=idx, kind=kind)
        t0 = time.monotonic()
        try:
            connection.execute(_get(s, "sql"))
        except Exception as exc:
            res.duration_ms = int((time.monotonic() - t0) * 1000)
            res.status = "error"
            res.message = str(exc)
            lg.log("info", "apply.step.error", f"step {idx} failed: {exc}",
                   invocation_id=invocation_id, index=idx, kind=kind)
            raise
        res.duration_ms = int((time.monotonic() - t0) * 1000)
        res.status = "success"
        g = done_at.get(idx)
        if g is not None and all(
            results[_get(x, "index")].status == "success" for x in _get(g, "steps")
        ):
            lg.log("info", "apply.step.done", _get(g, "description"),
                   invocation_id=invocation_id, index=_get(g, "first"),
                   last=_get(g, "last"), label=_get(g, "label"),
                   kind=_get(g, "kind"))

    def roll_back(group):
        connection.rollback()
        for s in group:
            res = results[_get(s, "index")]
            if res.status == "success":
                res.status = "rolled_back"

    main = [s for s in steps if _get(s, "phase") != "validate"]
    validate = [s for s in steps if _get(s, "phase") == "validate"]
    transactional = _get(_get(dialect, "capabilities"), "transactional_ddl")

    try:
        connection.execute(
            f"INSERT INTO {audit_rel} (invocation_id, project_name, target_name, "
            f"status, started_at) VALUES (?, ?, ?, ?, ?)",
            [invocation_id, project_name, target_name, "running", started],
        )

        failed = False
        if transactional:
            connection.begin()
        try:
            for sql in hooks_start or []:
                connection.execute(sql)
            for s in main:
                run_step(s)
            for sql in hooks_end or []:
                connection.execute(sql)
            if transactional:
                connection.commit()
        except Exception:
            failed = True
            if transactional:
                roll_back(main)

        if not failed:
            for g in mp.group_steps(validate):
                group = _get(g, "steps")
                if transactional:
                    connection.begin()
                try:
                    for s in group:
                        run_step(s)
                    if transactional:
                        connection.commit()
                except Exception:
                    if transactional:
                        roll_back(group)

        if failed:
            status = "error"
        elif any(results[_get(s, "index")].status != "success" for s in validate):
            status = "partial"
        else:
            status = "success"

        finished = _now()
        succeeded = sum(1 for r in results.values() if r.status == "success")
        manifest_json = None
        if status != "error":
            manifest_json = json.dumps(mt.manifest_to_dict(manifest))
        connection.execute(
            f"UPDATE {audit_rel} SET status = ?, finished_at = ?, steps_total = ?, "
            f"steps_succeeded = ?, dmt_version = ?, manifest_json = ? "
            f"WHERE invocation_id = ?",
            [status, finished, len(steps), succeeded, mt.dmt_version(),
             manifest_json, invocation_id],
        )
    finally:
        connection.execute(
            f"DELETE FROM {lock_rel} WHERE lock_name = ? AND invocation_id = ?",
            [lock_name, invocation_id],
        )

    return ApplyResult(
        invocation_id=invocation_id,
        status=status,
        started_at=_iso(started),
        finished_at=_iso(finished),
        steps=[results[_get(s, "index")] for s in steps],
    )


# ---------------------------------------------------------------------------
# read_previous / release_lock
# ---------------------------------------------------------------------------

def read_previous(connection, dialect, audit_schema, project_name, target_name,
                  *, repo_root=None):
    mt = _load(repo_root, "manifest-types", "manifest_types")
    audit_rel, _ = _relations(dialect, audit_schema, repo_root)
    sql = dialect.limit_query(
        f"SELECT manifest_json FROM {audit_rel} WHERE project_name = ? "
        f"AND target_name = ? AND status IN (?, ?) ORDER BY finished_at DESC",
        1,
    )
    try:
        rows = connection.query(sql, [project_name, target_name, "success", "partial"])
    except Exception:
        return None
    if not rows:
        return None
    return mt.manifest_from_dict(json.loads(rows[0].get("manifest_json")))


def release_lock(connection, dialect, audit_schema, project_name, target_name,
                 *, repo_root=None):
    _, lock_rel = _relations(dialect, audit_schema, repo_root)
    lock_name = f"{project_name}/{target_name}"
    rows = connection.query(
        f"SELECT invocation_id FROM {lock_rel} WHERE lock_name = ?", [lock_name]
    )
    connection.execute(f"DELETE FROM {lock_rel} WHERE lock_name = ?", [lock_name])
    return len(rows)
