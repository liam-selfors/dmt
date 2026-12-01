"""dmt deploy task: the verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import sys
import time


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


def _load(slug, modname, repo_root):
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    flat = os.path.join(base, modname + ".py")
    if os.path.isfile(flat):
        path = flat
        search = None
    else:
        path = os.path.join(base, modname, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        modname, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

_VERB_NAMES = ("debug", "plan", "apply", "test", "unlock")

_HELP_SELECT = "Include the entities these selectors match (repeatable)"
_HELP_EXCLUDE = "Leave out the entities these selectors match (repeatable)"
_HELP_STATE = "Read the previous manifest from DIR/manifest.json instead of the audit table"
_HELP_OFFLINE = "Plan against an empty catalog without connecting"
_HELP_ALLOW_DESTRUCTIVE = "Allow steps that drop or rebuild objects or narrow types"
_HELP_PLAN = "Apply this saved plan.json, refused when it is stale"
_HELP_BREAK_LOCK = "Release a stale deploy lock before applying"
_HELP_ALL = "Also test constraints the target enforces natively, and NOT NULL columns"
_HELP_SAMPLE_SIZE = "Violating rows to report per failing test (default: 5)"


class _ParserExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParserExit(status)


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer: %r" % text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer: %r" % text)
    return value


def _build_parser(verb, ct):
    parser = _Parser(prog="dmt " + verb, allow_abbrev=False)
    ct.add_common_arguments(parser)
    if verb in ("plan", "apply", "test"):
        parser.add_argument("--select", "-s", dest="select", metavar="S", nargs="+",
                            action="append", help=_HELP_SELECT)
        parser.add_argument("--exclude", dest="exclude", metavar="S", nargs="+",
                            action="append", help=_HELP_EXCLUDE)
    if verb in ("plan", "apply"):
        parser.add_argument("--state", dest="state", metavar="DIR", help=_HELP_STATE)
    if verb == "plan":
        parser.add_argument("--offline", dest="offline", action="store_true",
                            help=_HELP_OFFLINE)
    if verb == "apply":
        parser.add_argument("--allow-destructive", dest="allow_destructive",
                            action="store_true", help=_HELP_ALLOW_DESTRUCTIVE)
        parser.add_argument("--plan", dest="plan_file", metavar="FILE", help=_HELP_PLAN)
        parser.add_argument("--break-lock", dest="break_lock", action="store_true",
                            help=_HELP_BREAK_LOCK)
    if verb == "test":
        parser.add_argument("--all", dest="all", action="store_true", help=_HELP_ALL)
        parser.add_argument("--sample-size", dest="sample_size", metavar="N",
                            type=_positive_int, default=5, help=_HELP_SAMPLE_SIZE)
    return parser


def _flatten(groups):
    return [value for group in (groups or []) for value in group]


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

_EXIT_CODES = {
    "ConfigError": 3,
    "SelectorError": 3,
    "ConnectionFailed": 4,
    "PolicyRefused": 2,
    "LockHeld": 2,
}

_SECRET_MARKERS = ("password", "passphrase", "secret", "token", "keyfile_json", "dsn")


def _exit_code_for(exc):
    for cls in type(exc).__mro__:
        if cls.__name__ in _EXIT_CODES:
            return _EXIT_CODES[cls.__name__]
    return 1


def _is_secret(key):
    lowered = str(key).lower()
    return any(marker in lowered for marker in _SECRET_MARKERS)


def _compile(args, repo_root):
    ct = _load("compile-task", "compile_task", repo_root)
    ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    outcome = ct.compile_context(ctx, repo_root=repo_root)
    ct.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    return ctx, outcome


def _connect(ctx, repo_root):
    cn = _load("connectors", "connectors", repo_root)
    return cn.connect(_get(ctx, "target"), repo_root=repo_root)


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults") or {}
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _selected(args, manifest, state_manifest, repo_root):
    select = _flatten(getattr(args, "select", None))
    exclude = _flatten(getattr(args, "exclude", None))
    if not select and not exclude:
        return None
    se = _load("selector-engine", "selector_engine", repo_root)
    return list(se.select(manifest, select or None, exclude or None,
                          previous=state_manifest, repo_root=repo_root))


def _load_state(args, repo_root):
    state_dir = getattr(args, "state", None)
    if not state_dir:
        return None
    sc = _load("state-compare", "state_compare", repo_root)
    return sc.load_state(state_dir, repo_root=repo_root)


def _build_plan(args, ctx, manifest, conn, repo_root):
    """Build a plan; ``conn`` is None when planning offline."""
    mp = _load("migration-planner", "migration_planner", repo_root)
    dialect = _get(ctx, "dialect")
    state = _load_state(args, repo_root)
    previous = state
    if conn is None:
        mt = _load("manifest-types", "manifest_types", repo_root)
        catalog = mt.Manifest(metadata=mt.new_metadata())
    else:
        ci = _load("catalog-introspector", "catalog_introspector", repo_root)
        target = _get(ctx, "target")
        schemas = ci.schemas_for(manifest, extra=[])
        catalog = ci.introspect(conn, dialect, schemas,
                                database=_get(target, "database"), repo_root=repo_root)
        if state is None:
            de = _load("deploy-executor", "deploy_executor", repo_root)
            previous = de.read_previous(conn, dialect, _audit_schema(ctx),
                                        _get(_get(ctx, "project"), "name"),
                                        _get(target, "target_name"),
                                        repo_root=repo_root)
    selected = _selected(args, manifest, state, repo_root)
    return mp.plan(manifest, catalog, dialect, previous=previous, select=selected,
                   repo_root=repo_root)


def _run_results(command, status, results, elapsed_seconds, repo_root):
    mt = _load("manifest-types", "manifest_types", repo_root)
    return {
        "metadata": mt.new_metadata(),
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


def _elapsed(start):
    return round(time.monotonic() - start, 3)


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _cmd_debug(args, repo_root):
    ct = _load("compile-task", "compile_task", repo_root)
    mt = _load("manifest-types", "manifest_types", repo_root)
    cn = _load("connectors", "connectors", repo_root)
    ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    project_dir = _get(ctx, "project_dir")

    candidates = [
        getattr(args, "profiles_dir", None),
        os.environ.get("DMT_PROFILES_DIR"),
        project_dir,
        os.path.join(os.path.expanduser("~"), ".dmt"),
        os.path.join(os.path.expanduser("~"), ".dbt"),
    ]
    profiles_dir = next(
        (os.path.abspath(c) for c in candidates
         if c and os.path.isfile(os.path.join(c, "profiles.yml"))),
        None)

    adapter_type = _get(target, "type")
    print("dmt version: %s" % mt.dmt_version())
    print("project: %s" % _get(project, "name"))
    print("project directory: %s" % project_dir)
    print("profiles directory: %s" % profiles_dir)
    print("profile: %s" % _get(target, "profile_name"))
    print("target: %s" % _get(target, "target_name"))
    print("type: %s" % adapter_type)
    print("schema: %s" % _get(target, "schema"))
    print("database: %s" % _get(target, "database"))
    print("credentials:")
    credentials = _get(target, "credentials") or {}
    for key, value in credentials.items():
        print("  %s: %s" % (key, "***" if _is_secret(key) else value))

    sql = "SELECT 1 FROM DUAL" if adapter_type == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = cn.connect(target, repo_root=repo_root)
        conn.query(sql)
    except Exception as exc:
        print("Connection test: FAILED %s" % exc)
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK")
    return 0


def _cmd_plan(args, repo_root):
    ctx, outcome = _compile(args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    mp = _load("migration-planner", "migration_planner", repo_root)
    manifest = _get(outcome, "manifest")
    conn = None if args.offline else _connect(ctx, repo_root)
    try:
        try:
            p = _build_plan(args, ctx, manifest, conn, repo_root)
        except mp.PlanError as exc:
            print(str(exc), file=sys.stderr)
            return 1
    finally:
        if conn is not None:
            conn.close()
    mp.write_plan(p, _get(ctx, "target_dir"))
    sql = mp.render_sql(p)
    if sql:
        print(sql.rstrip("\n"))
    if _get(p, "steps"):
        summary = _get(p, "summary") or {}
        print("Plan: %s to add, %s safe, %s destructive" % (
            _get(summary, "additive", 0), _get(summary, "safe", 0),
            _get(summary, "destructive", 0)))
    else:
        print("No changes.")
    return 0


def _cmd_apply(args, repo_root):
    start = time.monotonic()
    ctx, outcome = _compile(args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    mp = _load("migration-planner", "migration_planner", repo_root)
    de = _load("deploy-executor", "deploy_executor", repo_root)
    manifest = _get(outcome, "manifest")
    project = _get(ctx, "project")
    target_dir = _get(ctx, "target_dir")
    conn = _connect(ctx, repo_root)
    try:
        try:
            p = _build_plan(args, ctx, manifest, conn, repo_root)
        except mp.PlanError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        if args.plan_file:
            saved = mp.read_plan(args.plan_file)
            saved_sql = [_get(s, "sql") for s in _get(saved, "steps") or []]
            fresh_sql = [_get(s, "sql") for s in _get(p, "steps") or []]
            if saved_sql != fresh_sql:
                print("plan is stale: re-run dmt plan", file=sys.stderr)
                return 2
            p = saved
        try:
            result = de.apply(
                p, conn, _get(ctx, "dialect"),
                manifest=manifest,
                audit_schema=_audit_schema(ctx),
                allow_destructive=args.allow_destructive,
                hooks_start=_get(project, "on_apply_start"),
                hooks_end=_get(project, "on_apply_end"),
                break_lock=args.break_lock,
                repo_root=repo_root)
        except (de.PolicyRefused, de.LockHeld) as exc:
            print(str(exc), file=sys.stderr)
            _write_run_results(target_dir, _run_results(
                "apply", "refused", [], _elapsed(start), repo_root))
            return 2
    finally:
        conn.close()

    descriptions = {_get(s, "index"): _get(s, "description") for s in _get(p, "steps") or []}
    steps = _get(result, "steps") or []
    results = []
    for step in steps:
        index = _get(step, "index")
        print("%s %s %s" % (index, _get(step, "status"), descriptions.get(index, "")))
        results.append({
            "index": index,
            "kind": _get(step, "kind"),
            "unique_id": _get(step, "unique_id"),
            "status": _get(step, "status"),
            "message": _get(step, "message"),
            "duration_ms": _get(step, "duration_ms"),
            "sql": _get(step, "sql"),
        })
    status = _get(result, "status")
    if status == "success":
        print("Apply complete: %d step(s)" % len(steps))
    else:
        failed = next((s for s in steps if _get(s, "status") == "error"), {})
        print("Apply failed at step %s: %s" % (_get(failed, "index", 0),
                                               _get(failed, "message", "")))
    _write_run_results(target_dir, _run_results(
        "apply", status, results, _elapsed(start), repo_root))
    return 0 if status == "success" else 1


def _cmd_test(args, repo_root):
    start = time.monotonic()
    ctx, outcome = _compile(args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    dc = _load("dialect-core", "dialect_core", repo_root)
    it = _load("integrity-tests", "integrity_tests", repo_root)
    manifest = _get(outcome, "manifest")
    dialect = _get(ctx, "dialect")
    selected = _selected(args, manifest, None, repo_root)

    nodes = _get(manifest, "nodes") or {}
    ids = selected if selected is not None else list(nodes)
    capabilities = _get(dialect, "capabilities")
    modes = {}
    for uid in ids:
        node = nodes[uid]
        if _get(node, "resource_type") != "entity":
            continue
        resolved = dc.resolve_enforcement(node, capabilities, strict=False)
        modes[uid] = _get(resolved, "modes")

    tests = it.build_tests(manifest, modes, dialect, select=selected,
                           include_native=args.all, repo_root=repo_root)
    conn = _connect(ctx, repo_root)
    try:
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size)
    finally:
        conn.close()

    results = []
    for res in _get(run, "results") or []:
        status = _get(res, "status")
        name = _get(res, "name")
        if status == "pass":
            print("PASS %s" % name)
        elif status == "fail":
            print("FAIL %s (%s violating rows)" % (name, _get(res, "failures")))
        else:
            print("ERROR %s: %s" % (name, _get(res, "message")))
        results.append(_as_dict(res))
    summary = _get(run, "summary") or {}
    print("Tests: %s passed, %s failed, %s errored" % (
        _get(summary, "pass", 0), _get(summary, "fail", 0), _get(summary, "error", 0)))
    run_status = _get(run, "status")
    _write_run_results(_get(ctx, "target_dir"), _run_results(
        "test", run_status, results, _elapsed(start), repo_root))
    return 1 if run_status == "fail" else 0


def _cmd_unlock(args, repo_root):
    ct = _load("compile-task", "compile_task", repo_root)
    de = _load("deploy-executor", "deploy_executor", repo_root)
    ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    conn = _connect(ctx, repo_root)
    try:
        count = de.release_lock(conn, _get(ctx, "dialect"), _audit_schema(ctx),
                                _get(_get(ctx, "project"), "name"),
                                _get(_get(ctx, "target"), "target_name"),
                                repo_root=repo_root)
    finally:
        conn.close()
    print("Released %s lock(s)" % count)
    return 0


_VERBS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}

_TOP_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]\n"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def run_results(command, status, results, elapsed_seconds):
    """Build the RunResults dict with fresh metadata."""
    return _run_results(command, status, results, elapsed_seconds, None)


def main(argv, *, repo_root=None):
    argv = list(argv)
    if not argv or argv[0] not in _VERBS:
        sys.stderr.write(_TOP_USAGE)
        return 3
    verb = argv[0]
    try:
        ct = _load("compile-task", "compile_task", repo_root)
        parser = _build_parser(verb, ct)
        try:
            args = parser.parse_args(argv[1:])
        except _ParserExit as exc:
            return 0 if exc.status == 0 else 3
        except _UsageError as exc:
            sys.stderr.write(parser.format_usage())
            sys.stderr.write("%s: error: %s\n" % (parser.prog, exc))
            return 3
        return _VERBS[verb](args, repo_root)
    except Exception as exc:
        print("error: %s" % exc, file=sys.stderr)
        return _exit_code_for(exc)
