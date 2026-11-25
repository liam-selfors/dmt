"""dmt deploy task: the verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import importlib.util
import json
import os
import sys
import time

VERBS = ("debug", "plan", "apply", "test", "unlock")
SECRET_KEYS = {
    "password",
    "private_key_passphrase",
    "token",
    "client_secret",
    "keyfile_json",
    "dsn",
}
EXIT_CODES = {
    "ConfigError": 3,
    "SelectorError": 3,
    "ConnectionFailed": 4,
    "PolicyRefused": 2,
    "LockHeld": 2,
}
USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]"


# ---------------------------------------------------------------- helpers


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _dep(slug, modname, repo_root):
    base = None
    if repo_root:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, modname + ".py")
    package_dir = None
    if not os.path.isfile(path):
        package_dir = os.path.join(base, modname)
        path = os.path.join(package_dir, "__init__.py")
    existing = sys.modules.get(modname)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        modname,
        path,
        submodule_search_locations=[package_dir] if package_dir else None,
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[modname] = mod
    spec.loader.exec_module(mod)
    return mod


def _exit_code_for(exc):
    for cls in type(exc).__mro__:
        if cls.__name__ in EXIT_CODES:
            return EXIT_CODES[cls.__name__]
    return None


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _UsageError(message)


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer: %r" % text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be a positive integer: %r" % text)
    return value


def _build_parser(verb, repo_root):
    ct = _dep("compile-task", "compile_task", repo_root)
    p = _Parser(prog="dmt " + verb, allow_abbrev=False)
    ct.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", nargs="+", action="extend", default=None)
        p.add_argument("--exclude", nargs="+", action="extend", default=None)
    if verb in ("plan", "apply"):
        p.add_argument("--state", default=None)
    if verb == "plan":
        p.add_argument("--offline", action="store_true", default=False)
    if verb == "apply":
        p.add_argument("--allow-destructive", action="store_true", default=False)
        p.add_argument("--plan", default=None)
        p.add_argument("--break-lock", action="store_true", default=False)
    if verb == "test":
        p.add_argument("--all", action="store_true", default=False)
        p.add_argument("--sample-size", type=_positive_int, default=5)
    return p


def _audit_schema(ctx):
    project = _get(ctx, "project")
    defaults = _get(project, "defaults") or {}
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _prepare(args, repo_root):
    ct = _dep("compile-task", "compile_task", repo_root)
    ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    outcome = ct.compile_context(ctx, repo_root=repo_root)
    if not _get(outcome, "ok"):
        ct.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
        return ctx, None
    return ctx, _get(outcome, "manifest")


def _load_state(args, repo_root):
    state_dir = getattr(args, "state", None)
    if state_dir:
        sc = _dep("state-compare", "state_compare", repo_root)
        return sc.load_state(state_dir, repo_root=repo_root)
    return None


def _selection(args, manifest, state, repo_root):
    if args.select or args.exclude:
        se = _dep("selector-engine", "selector_engine", repo_root)
        return se.select(manifest, args.select, args.exclude, previous=state, repo_root=repo_root)
    return None


def _compute_plan(ctx, manifest, conn, state, select, repo_root):
    mp = _dep("migration-planner", "migration_planner", repo_root)
    target = _get(ctx, "target")
    dialect = _get(ctx, "dialect")
    if conn is None:
        mt = _dep("manifest-types", "manifest_types", repo_root)
        catalog = mt.Manifest(
            metadata=mt.new_metadata(),
            project_name=None,
            target_name=_get(target, "target_name"),
            adapter_type=_get(target, "type"),
        )
        previous = state
    else:
        ci = _dep("catalog-introspector", "catalog_introspector", repo_root)
        catalog = ci.introspect(
            conn,
            dialect,
            ci.schemas_for(manifest, extra=[]),
            database=_get(target, "database"),
            repo_root=repo_root,
        )
        previous = state
        if previous is None:
            de = _dep("deploy-executor", "deploy_executor", repo_root)
            previous = de.read_previous(
                conn,
                dialect,
                _audit_schema(ctx),
                _get(_get(ctx, "project"), "name"),
                _get(target, "target_name"),
                repo_root=repo_root,
            )
    return mp.plan(manifest, catalog, dialect, previous=previous, select=select, repo_root=repo_root)


def _connect(ctx, repo_root):
    cn = _dep("connectors", "connectors", repo_root)
    return cn.connect(_get(ctx, "target"), repo_root=repo_root)


def _write_run_results(ctx, data):
    target_dir = _get(ctx, "target_dir")
    os.makedirs(target_dir, exist_ok=True)
    with open(os.path.join(target_dir, "run_results.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
        fh.write("\n")


def _step_dict(step):
    return {
        "index": _get(step, "index"),
        "kind": _get(step, "kind"),
        "unique_id": _get(step, "unique_id"),
        "status": _get(step, "status"),
        "message": _get(step, "message"),
        "duration_ms": _get(step, "duration_ms"),
        "sql": _get(step, "sql"),
    }


def _test_dict(result):
    fields = ("name", "unique_id", "kind", "constraint", "mode", "sql",
              "status", "failures", "sample", "message")
    return {f: _get(result, f) for f in fields}


# ---------------------------------------------------------------- library


def run_results(command, status, results, elapsed_seconds):
    mt = _dep("manifest-types", "manifest_types", None)
    return {
        "metadata": mt.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


# ---------------------------------------------------------------- verbs


def _profiles_dir(args, ctx):
    if args.profiles_dir:
        return os.path.abspath(args.profiles_dir)
    project_dir = _get(ctx, "project_dir")
    if os.path.isfile(os.path.join(project_dir, "profiles.yml")):
        return project_dir
    return os.path.join(os.path.expanduser("~"), ".dmt")


def _cmd_debug(args, repo_root):
    ct = _dep("compile-task", "compile_task", repo_root)
    mt = _dep("manifest-types", "manifest_types", repo_root)
    ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    out = sys.stdout
    print("dmt version: %s" % mt.dmt_version(), file=out)
    print("project: %s" % _get(project, "name"), file=out)
    print("project dir: %s" % _get(ctx, "project_dir"), file=out)
    print("profiles dir: %s" % _profiles_dir(args, ctx), file=out)
    print("profile: %s" % _get(target, "profile_name"), file=out)
    print("target: %s" % _get(target, "target_name"), file=out)
    print("type: %s" % _get(target, "type"), file=out)
    print("schema: %s" % _get(target, "schema"), file=out)
    print("database: %s" % _get(target, "database"), file=out)
    print("credentials:", file=out)
    for key, value in (_get(target, "credentials") or {}).items():
        shown = "***" if key in SECRET_KEYS else value
        print("  %s: %s" % (key, shown), file=out)
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = _connect(ctx, repo_root)
        conn.query(sql)
    except Exception as exc:
        print("Connection test: FAILED %s" % exc, file=out)
        return 4
    finally:
        if conn is not None:
            conn.close()
    print("Connection test: OK", file=out)
    return 0


def _cmd_plan(args, repo_root):
    mp = _dep("migration-planner", "migration_planner", repo_root)
    ctx, manifest = _prepare(args, repo_root)
    if manifest is None:
        return 1
    state = _load_state(args, repo_root)
    select = _selection(args, manifest, state, repo_root)
    conn = None if args.offline else _connect(ctx, repo_root)
    try:
        try:
            p = _compute_plan(ctx, manifest, conn, state, select, repo_root)
        except mp.PlanError as exc:
            for msg in exc.messages:
                print(msg, file=sys.stderr)
            return 1
    finally:
        if conn is not None:
            conn.close()
    mp.write_plan(p, _get(ctx, "target_dir"))
    steps = _get(p, "steps") or []
    if steps:
        print(mp.render_sql(p).rstrip("\n"))
        summary = _get(p, "summary") or {}
        print("Plan: %s to add, %s safe, %s destructive" % (
            _get(summary, "additive", 0),
            _get(summary, "safe", 0),
            _get(summary, "destructive", 0),
        ))
    else:
        print("No changes.")
    return 0


def _cmd_apply(args, repo_root):
    started = time.monotonic()
    mp = _dep("migration-planner", "migration_planner", repo_root)
    de = _dep("deploy-executor", "deploy_executor", repo_root)
    ctx, manifest = _prepare(args, repo_root)
    if manifest is None:
        return 1
    state = _load_state(args, repo_root)
    select = _selection(args, manifest, state, repo_root)
    project = _get(ctx, "project")
    conn = _connect(ctx, repo_root)
    try:
        try:
            fresh = _compute_plan(ctx, manifest, conn, state, select, repo_root)
        except mp.PlanError as exc:
            for msg in exc.messages:
                print(msg, file=sys.stderr)
            return 1
        p = fresh
        if args.plan:
            p = mp.read_plan(args.plan)
            saved_sql = [_get(s, "sql") for s in (_get(p, "steps") or [])]
            fresh_sql = [_get(s, "sql") for s in (_get(fresh, "steps") or [])]
            if saved_sql != fresh_sql:
                print("plan is stale: re-run dmt plan", file=sys.stderr)
                return 2
        try:
            result = de.apply(
                p,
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
        except (de.PolicyRefused, de.LockHeld) as exc:
            print(str(exc), file=sys.stderr)
            _write_run_results(ctx, run_results("apply", "refused", [], time.monotonic() - started))
            return 2
    finally:
        conn.close()
    descriptions = {_get(s, "index"): _get(s, "description") for s in (_get(p, "steps") or [])}
    steps = _get(result, "steps") or []
    for step in steps:
        idx = _get(step, "index")
        print("%s %s %s" % (idx, _get(step, "status"), descriptions.get(idx)))
    status = _get(result, "status")
    if status == "success":
        print("Apply complete: %d step(s)" % len(steps))
    else:
        failed = next((s for s in steps if _get(s, "status") == "error"), {})
        print("Apply failed at step %s: %s" % (_get(failed, "index", 0), _get(failed, "message", "")))
    _write_run_results(ctx, run_results(
        "apply", status, [_step_dict(s) for s in steps], time.monotonic() - started))
    return 0 if status == "success" else 1


def _cmd_test(args, repo_root):
    started = time.monotonic()
    dc = _dep("dialect-core", "dialect_core", repo_root)
    it = _dep("integrity-tests", "integrity_tests", repo_root)
    ctx, manifest = _prepare(args, repo_root)
    if manifest is None:
        return 1
    state = _load_state(args, repo_root)
    select = _selection(args, manifest, state, repo_root)
    dialect = _get(ctx, "dialect")
    capabilities = _get(dialect, "capabilities")
    modes = {}
    for uid, node in (_get(manifest, "nodes") or {}).items():
        if _get(node, "resource_type") != "entity":
            continue
        if select is not None and uid not in select:
            continue
        resolved = dc.resolve_enforcement(node, capabilities, strict=False)
        modes[uid] = _get(resolved, "modes")
    tests = it.build_tests(
        manifest, modes, dialect, select=select, include_native=args.all, repo_root=repo_root)
    conn = _connect(ctx, repo_root)
    try:
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size)
    finally:
        conn.close()
    results = _get(run, "results") or []
    for r in results:
        status = _get(r, "status")
        name = _get(r, "name")
        if status == "pass":
            print("PASS %s" % name)
        elif status == "fail":
            print("FAIL %s (%s violating rows)" % (name, _get(r, "failures")))
        else:
            print("ERROR %s: %s" % (name, _get(r, "message")))
    summary = _get(run, "summary") or {}
    print("Tests: %s passed, %s failed, %s errored" % (
        _get(summary, "pass", 0), _get(summary, "fail", 0), _get(summary, "error", 0)))
    run_status = _get(run, "status")
    _write_run_results(ctx, run_results(
        "test", run_status, [_test_dict(r) for r in results], time.monotonic() - started))
    return 1 if run_status == "fail" else 0


def _cmd_unlock(args, repo_root):
    ct = _dep("compile-task", "compile_task", repo_root)
    de = _dep("deploy-executor", "deploy_executor", repo_root)
    ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    conn = _connect(ctx, repo_root)
    try:
        n = de.release_lock(
            conn,
            _get(ctx, "dialect"),
            _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"),
            _get(_get(ctx, "target"), "target_name"),
            repo_root=repo_root,
        )
    finally:
        conn.close()
    print("Released %s lock(s)" % n)
    return 0


HANDLERS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}


def main(argv, *, repo_root=None):
    argv = list(argv)
    if not argv or argv[0] not in VERBS:
        print(USAGE, file=sys.stderr)
        return 3
    verb = argv[0]
    parser = _build_parser(verb, repo_root)
    try:
        args = parser.parse_args(argv[1:])
    except _UsageError:
        return 3
    try:
        return HANDLERS[verb](args, repo_root)
    except Exception as exc:
        code = _exit_code_for(exc)
        if code is None:
            raise
        print(str(exc), file=sys.stderr)
        return code
