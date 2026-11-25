"""Deploy Task: the dmt verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time

VERBS = ("debug", "plan", "apply", "test", "unlock")

USAGE = (
    "usage: dmt debug  [common]\n"
    "       dmt plan   [common] [--select S ...] [--exclude S ...] [--state DIR] [--offline]\n"
    "       dmt apply  [common] [--select S ...] [--exclude S ...] [--state DIR] "
    "[--allow-destructive] [--plan FILE] [--break-lock]\n"
    "       dmt test   [common] [--select S ...] [--exclude S ...] [--all] [--sample-size N]\n"
    "       dmt unlock [common]\n"
)

_SECRET_MARKERS = ("password", "secret", "token", "passphrase", "keyfile_json")


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(path) == "gen":
            return os.path.dirname(path)
        parent = os.path.dirname(path)
        if parent == path:
            return None
        path = parent


def _dep(slug, module_name, repo_root):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root() or "", "gen", slug)
    flat = os.path.join(base, module_name + ".py")
    pkg_dir = os.path.join(base, module_name)
    if os.path.isfile(flat):
        path = flat
        search = None
    else:
        path = os.path.join(pkg_dir, "__init__.py")
        search = [pkg_dir]
    real = os.path.realpath(path)
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == real:
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=search
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _as_dict(obj):
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return dataclasses.asdict(obj)
    return dict(obj)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)


def _positive_int(value):
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer: %r" % value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be a positive integer: %r" % value)
    return number


def _build_parser(verb, compile_task):
    parser = _Parser(prog="dmt " + verb, add_help=False, allow_abbrev=False)
    compile_task.add_common_arguments(parser)
    if verb in ("plan", "apply", "test"):
        parser.add_argument("--select", "-s", nargs="+", action="extend", default=None)
        parser.add_argument("--exclude", nargs="+", action="extend", default=None)
    if verb in ("plan", "apply"):
        parser.add_argument("--state", default=None)
    if verb == "plan":
        parser.add_argument("--offline", action="store_true", default=False)
    if verb == "apply":
        parser.add_argument("--allow-destructive", action="store_true", default=False)
        parser.add_argument("--plan", default=None)
        parser.add_argument("--break-lock", action="store_true", default=False)
    if verb == "test":
        parser.add_argument("--all", action="store_true", default=False)
        parser.add_argument("--sample-size", type=_positive_int, default=5)
    return parser


# ---------------------------------------------------------------------------
# Library
# ---------------------------------------------------------------------------

def run_results(command, status, results, elapsed_seconds):
    manifest_types = _dep("manifest-types", "manifest_types", None)
    return {
        "metadata": manifest_types.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def _write_run_results(target_dir, data):
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)
        fh.write("\n")


def main(argv, *, repo_root=None):
    argv = list(argv)
    if not argv or argv[0] not in VERBS:
        sys.stderr.write(USAGE)
        if argv:
            sys.stderr.write("dmt: error: unknown verb %r\n" % argv[0])
        else:
            sys.stderr.write("dmt: error: missing verb\n")
        return 3
    verb = argv[0]
    compile_task = _dep("compile-task", "compile_task", repo_root)
    parser = _build_parser(verb, compile_task)
    try:
        args = parser.parse_args(argv[1:])
    except _UsageError as exc:
        sys.stderr.write(USAGE)
        sys.stderr.write("dmt %s: error: %s\n" % (verb, exc))
        return 3
    handler = {
        "debug": _cmd_debug,
        "plan": _cmd_plan,
        "apply": _cmd_apply,
        "test": _cmd_test,
        "unlock": _cmd_unlock,
    }[verb]
    try:
        return handler(args, compile_task, repo_root)
    except Exception as exc:
        names = {cls.__name__ for cls in type(exc).__mro__}
        if names & {"ConfigError", "SelectorError"}:
            code = 3
        elif "ConnectionFailed" in names:
            code = 4
        elif names & {"PolicyRefused", "LockHeld"}:
            code = 2
        else:
            raise
        sys.stderr.write("%s\n" % exc)
        return code


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _audit_schema(ctx):
    project = _get(ctx, "project")
    defaults = _get(project, "defaults") or {}
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _compile(ctx, compile_task, repo_root):
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    if not _get(outcome, "ok"):
        compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
        return None
    return _get(outcome, "manifest")


def _selection(args, manifest, repo_root):
    if not (args.select or args.exclude):
        return None
    previous = None
    state_dir = getattr(args, "state", None)
    if state_dir:
        state_compare = _dep("state-compare", "state_compare", repo_root)
        previous = state_compare.load_state(state_dir, repo_root=repo_root)
    selector_engine = _dep("selector-engine", "selector_engine", repo_root)
    return selector_engine.select(
        manifest, args.select, args.exclude, previous=previous, repo_root=repo_root
    )


def _compute_plan(ctx, args, manifest, conn, select_ids, repo_root):
    migration_planner = _dep("migration-planner", "migration_planner", repo_root)
    dialect = _get(ctx, "dialect")
    target = _get(ctx, "target")
    project = _get(ctx, "project")
    if conn is None:
        manifest_types = _dep("manifest-types", "manifest_types", repo_root)
        catalog = manifest_types.Manifest()
    else:
        introspector = _dep("catalog-introspector", "catalog_introspector", repo_root)
        catalog = introspector.introspect(
            conn,
            dialect,
            introspector.schemas_for(manifest, extra=[]),
            database=_get(target, "database"),
            repo_root=repo_root,
        )
    if args.state:
        state_compare = _dep("state-compare", "state_compare", repo_root)
        previous = state_compare.load_state(args.state, repo_root=repo_root)
    elif conn is not None:
        executor = _dep("deploy-executor", "deploy_executor", repo_root)
        previous = executor.read_previous(
            conn,
            dialect,
            _audit_schema(ctx),
            _get(project, "name"),
            _get(target, "target_name"),
            repo_root=repo_root,
        )
    else:
        previous = None
    return migration_planner.plan(
        manifest, catalog, dialect, previous=previous, select=select_ids, repo_root=repo_root
    )


def _connect(ctx, repo_root):
    connectors = _dep("connectors", "connectors", repo_root)
    return connectors.connect(_get(ctx, "target"), repo_root=repo_root)


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _cmd_debug(args, compile_task, repo_root):
    manifest_types = _dep("manifest-types", "manifest_types", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    project_dir = _get(ctx, "project_dir")
    if getattr(args, "profiles_dir", None):
        profiles_dir = os.path.abspath(args.profiles_dir)
    elif os.path.isfile(os.path.join(project_dir, "profiles.yml")):
        profiles_dir = project_dir
    else:
        profiles_dir = os.path.expanduser("~/.dmt")
    out = sys.stdout
    out.write("dmt version: %s\n" % manifest_types.dmt_version())
    out.write("project: %s\n" % _get(project, "name"))
    out.write("project dir: %s\n" % project_dir)
    out.write("profiles dir: %s\n" % profiles_dir)
    out.write("profile: %s\n" % _get(target, "profile_name"))
    out.write("target: %s\n" % _get(target, "target_name"))
    out.write("type: %s\n" % _get(target, "type"))
    out.write("schema: %s\n" % _get(target, "schema"))
    out.write("database: %s\n" % _get(target, "database"))
    out.write("credentials:\n")
    for key, value in (_get(target, "credentials") or {}).items():
        lowered = str(key).lower()
        if any(marker in lowered for marker in _SECRET_MARKERS):
            value = "***"
        out.write("  %s: %s\n" % (key, value))
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = _connect(ctx, repo_root)
        conn.query(sql)
    except Exception as exc:
        names = {cls.__name__ for cls in type(exc).__mro__}
        if not names & {"ConnectionFailed", "QueryError"}:
            raise
        message = _get(exc, "message") or str(exc)
        out.write("Connection test: FAILED %s\n" % message)
        return 4
    finally:
        if conn is not None:
            conn.close()
    out.write("Connection test: OK\n")
    return 0


def _cmd_plan(args, compile_task, repo_root):
    migration_planner = _dep("migration-planner", "migration_planner", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    manifest = _compile(ctx, compile_task, repo_root)
    if manifest is None:
        return 1
    select_ids = _selection(args, manifest, repo_root)
    try:
        if args.offline:
            plan = _compute_plan(ctx, args, manifest, None, select_ids, repo_root)
        else:
            conn = _connect(ctx, repo_root)
            try:
                plan = _compute_plan(ctx, args, manifest, conn, select_ids, repo_root)
            finally:
                conn.close()
    except migration_planner.PlanError as exc:
        for message in _get(exc, "messages") or []:
            sys.stderr.write("%s\n" % message)
        return 1
    migration_planner.write_plan(plan, _get(ctx, "target_dir"))
    out = sys.stdout
    out.write(migration_planner.render_sql(plan))
    out.write("\n")
    if _get(plan, "steps"):
        summary = _get(plan, "summary") or {}
        out.write(
            "Plan: %s to add, %s safe, %s destructive\n"
            % (
                _get(summary, "additive", 0),
                _get(summary, "safe", 0),
                _get(summary, "destructive", 0),
            )
        )
    else:
        out.write("No changes.\n")
    return 0


def _cmd_apply(args, compile_task, repo_root):
    started = time.monotonic()
    migration_planner = _dep("migration-planner", "migration_planner", repo_root)
    executor = _dep("deploy-executor", "deploy_executor", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    manifest = _compile(ctx, compile_task, repo_root)
    if manifest is None:
        return 1
    select_ids = _selection(args, manifest, repo_root)
    project = _get(ctx, "project")
    target_dir = _get(ctx, "target_dir")
    conn = _connect(ctx, repo_root)
    try:
        try:
            plan = _compute_plan(ctx, args, manifest, conn, select_ids, repo_root)
        except migration_planner.PlanError as exc:
            for message in _get(exc, "messages") or []:
                sys.stderr.write("%s\n" % message)
            return 1
        if args.plan:
            saved = migration_planner.read_plan(args.plan)
            saved_sql = [_get(s, "sql") for s in _get(saved, "steps") or []]
            fresh_sql = [_get(s, "sql") for s in _get(plan, "steps") or []]
            if saved_sql != fresh_sql:
                sys.stderr.write("plan is stale: re-run dmt plan\n")
                return 2
            plan = saved
        try:
            result = executor.apply(
                plan,
                conn,
                _get(ctx, "dialect"),
                manifest=manifest,
                audit_schema=_audit_schema(ctx),
                allow_destructive=args.allow_destructive,
                hooks_start=_get(project, "on_apply_start"),
                hooks_end=_get(project, "on_apply_end"),
                break_lock=args.break_lock,
                repo_root=repo_root,
            )
        except (executor.PolicyRefused, executor.LockHeld) as exc:
            sys.stderr.write("%s\n" % exc)
            _write_run_results(
                target_dir, run_results("apply", "refused", [], time.monotonic() - started)
            )
            return 2
    finally:
        conn.close()
    descriptions = {
        _get(s, "index"): _get(s, "description") for s in _get(plan, "steps") or []
    }
    steps = _get(result, "steps") or []
    out = sys.stdout
    records = []
    for step in steps:
        index = _get(step, "index")
        status = _get(step, "status")
        out.write("%s %s %s\n" % (index, status, descriptions.get(index, "")))
        records.append(
            {
                "index": index,
                "kind": _get(step, "kind"),
                "unique_id": _get(step, "unique_id"),
                "status": status,
                "message": _get(step, "message"),
                "duration_ms": _get(step, "duration_ms"),
                "sql": _get(step, "sql"),
            }
        )
    status = _get(result, "status")
    if status == "success":
        out.write("Apply complete: %d step(s)\n" % len(steps))
    else:
        failed = next((s for s in steps if _get(s, "status") == "error"), None)
        index = _get(failed, "index") if failed is not None else 0
        message = _get(failed, "message") if failed is not None else ""
        out.write("Apply failed at step %s: %s\n" % (index, message))
    _write_run_results(
        target_dir, run_results("apply", status, records, time.monotonic() - started)
    )
    return 0 if status == "success" else 1


def _cmd_test(args, compile_task, repo_root):
    started = time.monotonic()
    dialect_core = _dep("dialect-core", "dialect_core", repo_root)
    integrity_tests = _dep("integrity-tests", "integrity_tests", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    manifest = _compile(ctx, compile_task, repo_root)
    if manifest is None:
        return 1
    select_ids = _selection(args, manifest, repo_root)
    dialect = _get(ctx, "dialect")
    capabilities = _get(dialect, "capabilities")
    modes = {}
    for uid, node in (_get(manifest, "nodes") or {}).items():
        if _get(node, "resource_type") != "entity":
            continue
        if select_ids is not None and uid not in select_ids:
            continue
        resolved = dialect_core.resolve_enforcement(node, capabilities, strict=False)
        modes[uid] = _get(resolved, "modes")
    tests = integrity_tests.build_tests(
        manifest,
        modes,
        dialect,
        select=select_ids,
        include_native=args.all,
        repo_root=repo_root,
    )
    conn = _connect(ctx, repo_root)
    try:
        run = integrity_tests.run_tests(tests, conn, dialect, sample_size=args.sample_size)
    finally:
        conn.close()
    out = sys.stdout
    records = []
    for result in _get(run, "results") or []:
        name = _get(result, "name")
        status = _get(result, "status")
        if status == "pass":
            out.write("PASS %s\n" % name)
        elif status == "fail":
            out.write("FAIL %s (%s violating rows)\n" % (name, _get(result, "failures")))
        else:
            out.write("ERROR %s: %s\n" % (name, _get(result, "message")))
        records.append(_as_dict(result))
    summary = _get(run, "summary") or {}
    out.write(
        "Tests: %s passed, %s failed, %s errored\n"
        % (_get(summary, "pass", 0), _get(summary, "fail", 0), _get(summary, "error", 0))
    )
    status = _get(run, "status")
    _write_run_results(
        _get(ctx, "target_dir"),
        run_results("test", status, records, time.monotonic() - started),
    )
    return 1 if status == "fail" else 0


def _cmd_unlock(args, compile_task, repo_root):
    executor = _dep("deploy-executor", "deploy_executor", repo_root)
    ctx = compile_task.build_context(args, repo_root=repo_root)
    conn = _connect(ctx, repo_root)
    try:
        count = executor.release_lock(
            conn,
            _get(ctx, "dialect"),
            _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"),
            _get(_get(ctx, "target"), "target_name"),
            repo_root=repo_root,
        )
    finally:
        conn.close()
    sys.stdout.write("Released %s lock(s)\n" % count)
    return 0
