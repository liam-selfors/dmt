"""dmt verbs that touch a warehouse: debug, plan, apply, test and unlock."""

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


def _load(name, repo_root):
    slug = name.replace("_", "-")
    base = None
    if repo_root:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    package_init = os.path.join(base, name, "__init__.py")
    is_package = os.path.isfile(package_init)
    path = package_init if is_package else os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    if is_package:
        spec = importlib.util.spec_from_file_location(
            name, path, submodule_search_locations=[os.path.dirname(path)])
    else:
        spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class _Env:
    def __init__(self, repo_root):
        self.repo_root = repo_root

    def __getattr__(self, name):
        return _load(name, self.__dict__["repo_root"])


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _UsageExit(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write(f"{self.prog}: error: {message}\n")
        raise _UsageExit(3)

    def exit(self, status=0, message=None):
        raise _UsageExit(3 if status else 0)


_USAGE = (
    "usage: dmt {debug,plan,apply,test,unlock} [options]\n"
    "  dmt debug  [common]\n"
    "  dmt plan   [common] [--select S ...] [--exclude S ...] [--state DIR] [--offline] "
    "[--detailed-exitcode] [--preflight] [--sample-size N]\n"
    "  dmt apply  [common] [--select S ...] [--exclude S ...] [--state DIR] "
    "[--allow-destructive] [--plan FILE] [--break-lock] [--preflight] [--sample-size N] "
    "[--skip-convergence-check]\n"
    "  dmt test   [common] [--select S ...] [--exclude S ...] [--all] [--sample-size N] "
    "[--fixtures]\n"
    "  dmt unlock [common]\n"
)

_HELP = {
    "select": "Include the entities these selectors match (repeatable)",
    "exclude": "Leave out the entities these selectors match (repeatable)",
    "state": "Read the previous manifest from DIR/manifest.json instead of the audit table",
    "offline": "Plan against an empty catalog without connecting",
    "detailed_exitcode": "Exit 2 when the plan has changes and 0 when it has none (1 still means an error)",
    "preflight": "Count existing rows that violate each constraint the plan would enforce, "
                 "and stop before applying if any do",
    "skip_convergence_check": "Do not re-plan after a successful apply to confirm nothing is left to change",
    "allow_destructive": "Allow steps that drop or rebuild objects or narrow types",
    "plan": "Apply this saved plan.json, refused when it is stale",
    "break_lock": "Release a stale deploy lock before applying",
    "all": "Also test constraints the target enforces natively, and NOT NULL columns",
    "sample_size": "Violating rows to report per failing test (default: 5)",
    "fixtures": "Run the project's constraint fixtures instead of the integrity tests",
}


def _positive_int(text):
    try:
        value = int(text)
    except ValueError:
        value = 0
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be a positive integer: {text}")
    return value


def _build_parser(verb, compile_task):
    p = _Parser(prog=f"dmt {verb}", allow_abbrev=False)
    compile_task.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", nargs="+", action="append", metavar="S",
                       help=_HELP["select"])
        p.add_argument("--exclude", nargs="+", action="append", metavar="S",
                       help=_HELP["exclude"])
    if verb in ("plan", "apply"):
        p.add_argument("--state", metavar="DIR", help=_HELP["state"])
    if verb == "plan":
        p.add_argument("--offline", action="store_true", help=_HELP["offline"])
        p.add_argument("--detailed-exitcode", action="store_true",
                       help=_HELP["detailed_exitcode"])
    if verb == "apply":
        p.add_argument("--allow-destructive", action="store_true",
                       help=_HELP["allow_destructive"])
        p.add_argument("--plan", metavar="FILE", help=_HELP["plan"])
        p.add_argument("--break-lock", action="store_true", help=_HELP["break_lock"])
    if verb in ("plan", "apply"):
        p.add_argument("--preflight", action="store_true", help=_HELP["preflight"])
    if verb == "apply":
        p.add_argument("--skip-convergence-check", action="store_true",
                       help=_HELP["skip_convergence_check"])
    if verb == "test":
        p.add_argument("--all", action="store_true", help=_HELP["all"])
    if verb in ("plan", "apply", "test"):
        p.add_argument("--sample-size", type=_positive_int, metavar="N",
                       help=_HELP["sample_size"])
    if verb == "test":
        p.add_argument("--fixtures", action="store_true", help=_HELP["fixtures"])
    return p


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _out(line):
    sys.stdout.write(f"{line}\n")


def _err(line):
    sys.stderr.write(f"{line}\n")


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str)
        f.write("\n")


def _run_results(manifest_types, command, status, results, elapsed_seconds):
    return {
        "metadata": manifest_types.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": list(results),
    }


def run_results(command, status, results, elapsed_seconds):
    return _run_results(_load("manifest_types", None), command, status, results,
                        elapsed_seconds)


def _write_run_results(env, ctx, command, status, results, started):
    data = _run_results(env.manifest_types, command, status, results,
                        round(time.monotonic() - started, 3))
    _write_json(os.path.join(_get(ctx, "target_dir"), "run_results.json"), data)


def _context(env, args):
    return env.compile_task.build_context(args, needs_target=True, repo_root=env.repo_root)


def _compile(env, ctx):
    outcome = env.compile_task.compile_context(ctx, repo_root=env.repo_root)
    if not _get(outcome, "ok"):
        env.compile_task.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
        return None
    return _get(outcome, "manifest")


def _flatten(groups):
    if not groups:
        return None
    return [value for group in groups for value in group]


def _state(env, args):
    path = getattr(args, "state", None)
    if path:
        return env.state_compare.load_state(path, repo_root=env.repo_root)
    return None


def _selection(env, manifest, args, state):
    select = _flatten(args.select)
    exclude = _flatten(args.exclude)
    if select is None and exclude is None:
        return None
    return env.selector_engine.select(manifest, select, exclude, previous=state,
                                      repo_root=env.repo_root)


def _connect(env, ctx):
    return env.connectors.connect(_get(ctx, "target"), repo_root=env.repo_root)


def _audit_schema(ctx):
    defaults = _get(_get(ctx, "project"), "defaults")
    return _get(defaults, "audit_schema") or _get(_get(ctx, "target"), "schema")


def _catalog(env, ctx, manifest, conn):
    if conn is None:
        return env.manifest_types.Manifest()
    return env.catalog_introspector.introspect(
        conn, _get(ctx, "dialect"),
        env.catalog_introspector.schemas_for(manifest, extra=[]),
        database=_get(_get(ctx, "target"), "database"),
        repo_root=env.repo_root)


def _compute(env, ctx, manifest, selection, conn, state):
    catalog = _catalog(env, ctx, manifest, conn)
    if state is not None:
        previous = state
    elif conn is not None:
        previous = env.deploy_executor.read_previous(
            conn, _get(ctx, "dialect"), _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"), _get(_get(ctx, "target"), "target_name"),
            repo_root=env.repo_root)
    else:
        previous = None
    plan = env.migration_planner.plan(manifest, catalog, _get(ctx, "dialect"),
                                      previous=previous, select=selection,
                                      repo_root=env.repo_root)
    return plan, catalog


def _print_plan_error(error):
    for message in _get(error, "messages"):
        _err(message)


# ---------------------------------------------------------------------------
# Refusals (E501, E502)
# ---------------------------------------------------------------------------

_FK_BLOCKED = ("rebuild_table", "rename_table", "rename_column", "drop_column",
               "alter_column_type", "alter_column_nullable")


def _find_column(node, name):
    for column in _get(node, "columns"):
        if _get(column, "name").lower() == name.lower():
            return column
    return None


def _refusals(env, ctx, manifest, plan, catalog, conn):
    mt = env.manifest_types
    dialect = _get(ctx, "dialect")
    steps = _get(plan, "steps")
    nodes = _get(manifest, "nodes")
    cat_nodes = list(_get(catalog, "nodes").values())
    cat_by_key = {mt.relation_key(n).lower(): n for n in cat_nodes}
    cat_key_by_uid = {_get(n, "unique_id"): mt.relation_key(n).lower() for n in cat_nodes}

    renamed = set()
    for step in steps:
        kinds = [_get(step, "kind")] + [_get(r, "kind") for r in _get(step, "reasons")]
        if "rename_table" in kinds:
            renamed.add(_get(step, "unique_id"))

    def cat_key(node):
        if _get(node, "unique_id") in renamed and _get(node, "renamed_from"):
            node = dataclasses.replace(node, name=_get(node, "renamed_from"))
        return mt.relation_key(node).lower()

    refusals = []

    # E501: a required column added to a table that has rows.
    seen = set()
    has_rows = {}
    for step in steps:
        uid = _get(step, "unique_id")
        node = nodes.get(uid)
        for reason in _get(step, "reasons"):
            if _get(reason, "kind") != "add_column":
                continue
            if not _get(_get(reason, "detail"), "requires_empty_table"):
                continue
            column_name = _get(reason, "column")
            if _get(_find_column(node, column_name), "identity"):
                continue
            key = (uid, column_name.lower())
            if key in seen:
                continue
            seen.add(key)
            ckey = cat_key(node)
            if ckey not in has_rows:
                cnode = cat_by_key.get(ckey)
                has_rows[ckey] = cnode is not None and bool(conn.query(dialect.limit_query(
                    f"SELECT 1 AS dmt_row FROM {dialect.relation(cnode)}", 1)))
            if has_rows[ckey]:
                rk = mt.relation_key(node)
                refusals.append({
                    "code": "E501",
                    "relation_key": rk,
                    "column": column_name,
                    "path": _get(node, "original_file_path"),
                    "message": (
                        f"Cannot add {rk}.{column_name}: the table has rows, and the column "
                        "is not nullable and has no default. Give it a default, or add it as "
                        "nullable, fill it, and then set nullable: false."),
                })

    # E502: a change DuckDB refuses while a foreign key depends on the table.
    if _get(_get(dialect, "capabilities"), "index_blocks_alter"):
        desired_by_cat = {}
        for node in nodes.values():
            desired_by_cat.setdefault(cat_key(node), node)
        dropped = {_get(s, "relation_key").lower() for s in steps
                   if _get(s, "kind") == "drop_table"}

        def fk_name(dnode, cfk):
            ref_key = cat_key_by_uid.get(_get(cfk, "ref_unique_id"))
            columns = [c.lower() for c in _get(cfk, "columns")]
            if dnode is not None:
                for dfk in _get(dnode, "foreign_keys"):
                    ref = nodes.get(_get(dfk, "ref_unique_id"))
                    if (ref is not None and cat_key(ref) == ref_key
                            and [c.lower() for c in _get(dfk, "columns")] == columns):
                        return _get(dfk, "name")
            return _get(cfk, "name")

        seen_fk = set()
        for step in steps:
            uid = _get(step, "unique_id")
            node = nodes.get(uid)
            rebuild = _get(step, "kind") == "rebuild_table"
            for reason in _get(step, "reasons"):
                kind = "rebuild_table" if rebuild else _get(reason, "kind")
                column = None if rebuild else _get(reason, "column")
                if kind == "add_column":
                    blocks = _get(_find_column(node, column), "nullable") is False
                else:
                    blocks = kind in _FK_BLOCKED
                if not blocks:
                    continue
                ckey = cat_key(node) if node is not None else _get(step, "relation_key").lower()
                cnode = cat_by_key.get(ckey)
                if cnode is None:
                    continue
                rk = mt.relation_key(node) if node is not None else mt.relation_key(cnode)
                path = _get(node, "original_file_path")
                for other in cat_nodes:
                    okey = mt.relation_key(other).lower()
                    if okey == ckey or okey in dropped:
                        continue
                    for cfk in _get(other, "foreign_keys"):
                        if _get(cfk, "ref_unique_id") != _get(cnode, "unique_id"):
                            continue
                        dedup = (ckey, okey, _get(cfk, "name"))
                        if dedup in seen_fk:
                            continue
                        seen_fk.add(dedup)
                        dref = desired_by_cat.get(okey)
                        name = fk_name(dref, cfk)
                        ref_rk = mt.relation_key(dref) if dref is not None else mt.relation_key(other)
                        refusals.append({
                            "code": "E502",
                            "relation_key": rk,
                            "column": column,
                            "path": path,
                            "message": (
                                f"Cannot change {rk}: the foreign key {name} of {ref_rk} depends "
                                "on it, and DuckDB can't alter or rebuild a table that a foreign "
                                "key depends on, or drop the key. Set the key's enforcement to "
                                f"test in the model, recreate {ref_rk} without it (CREATE TABLE "
                                f"... AS SELECT * FROM {ref_rk}, drop the table and rename the "
                                "copy; the next apply restores its other keys), and plan again."),
                        })
                if kind == "drop_column":
                    for cfk in _get(cnode, "foreign_keys"):
                        dedup = (ckey, ckey, _get(cfk, "name"))
                        if dedup in seen_fk:
                            continue
                        seen_fk.add(dedup)
                        name = fk_name(desired_by_cat.get(ckey), cfk)
                        refusals.append({
                            "code": "E502",
                            "relation_key": rk,
                            "column": column,
                            "path": path,
                            "message": (
                                f"Cannot drop {rk}.{column}: the table's foreign key {name} "
                                "depends on it, and DuckDB can't drop a column of a table that "
                                "holds a foreign key, or drop the key. Set the key's enforcement "
                                f"to test in the model, recreate {rk} without it (CREATE TABLE "
                                f"... AS SELECT * FROM {rk}, drop the table and rename the copy; "
                                "the next apply restores its other keys), and plan again."),
                        })
    return refusals


def _print_refusals(refusals):
    for refusal in refusals:
        path = _get(refusal, "path")
        prefix = f"{path}: " if path else ""
        _err(f"{prefix}error {_get(refusal, 'code')}: {_get(refusal, 'message')}")


def _write_refused_plan(env, ctx, plan, refusals):
    target_dir = _get(ctx, "target_dir")
    sql_path = os.path.join(target_dir, "plan.sql")
    if os.path.exists(sql_path):
        os.remove(sql_path)
    _write_json(os.path.join(target_dir, "plan.json"), {
        "metadata": env.manifest_types.new_metadata(),
        "project_name": _get(plan, "project_name"),
        "target_name": _get(plan, "target_name"),
        "adapter_type": _get(plan, "adapter_type"),
        "refusals": refusals,
    })


# ---------------------------------------------------------------------------
# Preflight
# ---------------------------------------------------------------------------

def _preflight(env, ctx, manifest, plan, catalog, conn, sample_size):
    mt = env.manifest_types
    nodes = _get(manifest, "nodes")
    enforcement = _get(plan, "enforcement")
    cat_keys = {mt.relation_key(n).lower() for n in _get(catalog, "nodes").values()}
    constraint_targets = set()
    not_null_targets = set()
    for step in _get(plan, "steps"):
        uid = _get(step, "unique_id")
        kind = _get(step, "kind")
        if kind == "add_constraint":
            modes = _get(enforcement, uid)
            for reason in _get(step, "reasons"):
                name = _get(reason, "constraint")
                if _get(modes, name) == "native":
                    constraint_targets.add((uid, name))
        elif kind == "alter_column_nullable":
            for reason in _get(step, "reasons"):
                if _get(_get(reason, "detail"), "nullable") is False:
                    not_null_targets.add((uid, _get(reason, "column")))
        elif kind == "rebuild_table":
            for name, mode in _get(enforcement, uid).items():
                if mode == "native":
                    constraint_targets.add((uid, name))
            for column in _get(nodes[uid], "columns"):
                if not _get(column, "nullable"):
                    not_null_targets.add((uid, _get(column, "name")))
    entities = sorted({uid for uid, _ in constraint_targets | not_null_targets
                       if mt.relation_key(nodes[uid]).lower() in cat_keys})
    entity_set = set(entities)
    dialect = _get(ctx, "dialect")
    tests = env.integrity_tests.build_tests(manifest, enforcement, dialect, select=entities,
                                            include_native=True, repo_root=env.repo_root)

    def wanted(test):
        key = (_get(test, "unique_id"), _get(test, "constraint"))
        if key[0] not in entity_set:
            return False
        if _get(test, "kind") == "not_null":
            return key in not_null_targets
        return key in constraint_targets

    chosen = [t for t in tests if wanted(t)]
    run = env.integrity_tests.run_tests(chosen, conn, dialect, sample_size=sample_size)
    violated = 0
    for result in _get(run, "results"):
        status = _get(result, "status")
        rk = mt.relation_key(nodes[_get(result, "unique_id")])
        constraint = _get(result, "constraint")
        if status == "fail":
            violated += 1
            _out(f"Preflight: {_get(result, 'failures')} existing rows violate "
                 f"{constraint} on {rk}")
            for row in _get(result, "sample"):
                _out(f"  {json.dumps(row, default=str)}")
        elif status == "error":
            _out(f"Preflight: could not check {constraint} on {rk}: {_get(result, 'message')}")
    _out(f"Preflight: {len(chosen)} constraint(s) checked, {violated} violated")
    return violated > 0


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

_SECRET_WORDS = ("password", "passphrase", "secret", "token", "keyfile_json", "dsn")


def _profiles_dir(args, ctx):
    if getattr(args, "profiles_dir", None):
        return os.path.abspath(args.profiles_dir)
    candidates = [os.environ.get("DMT_PROFILES_DIR"), _get(ctx, "project_dir"),
                  os.path.expanduser("~/.dmt"), os.path.expanduser("~/.dbt")]
    for candidate in candidates:
        if candidate and os.path.isfile(os.path.join(candidate, "profiles.yml")):
            return os.path.abspath(candidate)
    return None


def _cmd_debug(env, args):
    ctx = _context(env, args)
    project = _get(ctx, "project")
    target = _get(ctx, "target")
    _out(f"dmt version: {env.manifest_types.dmt_version()}")
    _out(f"Project: {_get(project, 'name')} ({_get(ctx, 'project_dir')})")
    _out(f"Profiles directory: {_profiles_dir(args, ctx)}")
    _out(f"Profile: {_get(target, 'profile_name')}")
    _out(f"Target: {_get(target, 'target_name')}")
    _out(f"  type: {_get(target, 'type')}")
    _out(f"  schema: {_get(target, 'schema')}")
    _out(f"  database: {_get(target, 'database')}")
    for key, value in _get(target, "credentials").items():
        secret = any(word in key.lower() for word in _SECRET_WORDS)
        _out(f"  {key}: {'***' if secret else value}")
    sql = "SELECT 1 FROM DUAL" if _get(target, "type") == "oracle" else "SELECT 1"
    conn = None
    try:
        conn = _connect(env, ctx)
        conn.query(sql)
    except Exception as exc:  # noqa: BLE001 - reported as a failed connection test
        _out(f"Connection test: FAILED {exc}")
        return 4
    finally:
        if conn is not None:
            conn.close()
    _out("Connection test: OK")
    return 0


def _cmd_plan(env, args):
    ctx = _context(env, args)
    manifest = _compile(env, ctx)
    if manifest is None:
        return 1
    state = _state(env, args)
    selection = _selection(env, manifest, args, state)
    mp = env.migration_planner
    conn = None if args.offline else _connect(env, ctx)
    try:
        try:
            plan, catalog = _compute(env, ctx, manifest, selection, conn, state)
        except mp.PlanError as exc:
            _print_plan_error(exc)
            return 1
        if conn is not None:
            refusals = _refusals(env, ctx, manifest, plan, catalog, conn)
            if refusals:
                _print_refusals(refusals)
                _write_refused_plan(env, ctx, plan, refusals)
                return 2
        mp.write_plan(plan, _get(ctx, "target_dir"))
        text = mp.render_sql(plan)
        if text:
            _out(text.rstrip("\n"))
        for warning in _get(plan, "warnings"):
            _out(f"Warning: {warning}")
        steps = _get(plan, "steps")
        if steps:
            summary = _get(plan, "summary")
            _out(f"Plan: {_get(summary, 'additive')} to add, {_get(summary, 'safe')} safe, "
                 f"{_get(summary, 'destructive')} destructive")
        else:
            _out("No changes.")
        if args.preflight and _preflight(env, ctx, manifest, plan, catalog, conn,
                                         args.sample_size or 5):
            return 1
        if args.detailed_exitcode and steps:
            return 2
        return 0
    finally:
        if conn is not None:
            conn.close()


def _group_status(statuses):
    for status in ("error", "rolled_back", "skipped"):
        if status in statuses:
            return status
    return "success"


def _step_result(step):
    return {
        "index": _get(step, "index"),
        "kind": _get(step, "kind"),
        "unique_id": _get(step, "unique_id"),
        "status": _get(step, "status"),
        "message": _get(step, "message"),
        "duration_ms": _get(step, "duration_ms"),
        "sql": _get(step, "sql"),
    }


def _converged(env, ctx, manifest, selection, conn):
    mp = env.migration_planner
    catalog = _catalog(env, ctx, manifest, conn)
    fresh = mp.plan(manifest, catalog, _get(ctx, "dialect"), previous=manifest,
                    select=selection, repo_root=env.repo_root)
    steps = _get(fresh, "steps")
    if steps:
        groups = mp.group_steps(steps)
        _out(f"Apply did not converge: a fresh plan still has {len(groups)} change(s):")
        for group in groups:
            _out(f"  {_get(group, 'label')} {_get(group, 'description')}")
        return False
    _out("Converged: a fresh plan has no changes.")
    return True


def _cmd_apply(env, args):
    started = time.monotonic()
    ctx = _context(env, args)
    manifest = _compile(env, ctx)
    if manifest is None:
        return 1
    state = _state(env, args)
    selection = _selection(env, manifest, args, state)
    mp = env.migration_planner
    de = env.deploy_executor

    def refused():
        _write_run_results(env, ctx, "apply", "refused", [], started)
        return 2

    if args.plan:
        with open(args.plan, encoding="utf-8") as f:
            raw = json.load(f)
        if "refusals" in raw:
            _print_refusals(raw["refusals"])
            return refused()

    conn = _connect(env, ctx)
    try:
        try:
            plan, catalog = _compute(env, ctx, manifest, selection, conn, state)
        except mp.PlanError as exc:
            _print_plan_error(exc)
            return 1
        refusals = _refusals(env, ctx, manifest, plan, catalog, conn)
        if refusals:
            _print_refusals(refusals)
            return refused()
        if args.plan:
            saved = mp.read_plan(args.plan)
            saved_sql = [_get(s, "sql") for s in _get(saved, "steps")]
            fresh_sql = [_get(s, "sql") for s in _get(plan, "steps")]
            if saved_sql != fresh_sql:
                _err("plan is stale: re-run dmt plan")
                return refused()
            plan = saved
        if args.preflight and _preflight(env, ctx, manifest, plan, catalog, conn,
                                         args.sample_size or 5):
            _err("Apply refused: existing rows violate constraints the plan would enforce")
            return refused()
        project = _get(ctx, "project")
        try:
            result = de.apply(plan, conn, _get(ctx, "dialect"), manifest=manifest,
                              audit_schema=_audit_schema(ctx),
                              allow_destructive=args.allow_destructive,
                              hooks_start=_get(project, "on_apply_start"),
                              hooks_end=_get(project, "on_apply_end"),
                              break_lock=args.break_lock, repo_root=env.repo_root)
        except (de.PolicyRefused, de.LockHeld) as exc:
            _err(str(exc))
            return refused()

        result_steps = _get(result, "steps")
        status = _get(result, "status")
        by_index = {_get(s, "index"): _get(s, "status") for s in result_steps}
        groups = mp.group_steps(_get(plan, "steps"))
        validate_total = 0
        validate_failed = 0
        for group in groups:
            group_steps = _get(group, "steps")
            group_status = _group_status([by_index.get(_get(s, "index")) for s in group_steps])
            _out(f"{_get(group, 'label')} {group_status} {_get(group, 'description')}")
            if _get(group_steps[0], "phase") == "validate":
                validate_total += 1
                if group_status != "success":
                    validate_failed += 1
        results = [_step_result(s) for s in result_steps]

        if status == "error":
            failed = next((s for s in result_steps if _get(s, "status") == "error"), None)
            _out(f"Apply failed at step {_get(failed, 'index')}: {_get(failed, 'message')}")
            _write_run_results(env, ctx, "apply", "error", results, started)
            return 1
        if status == "partial":
            _out(f"Apply partly complete: {validate_failed} of {validate_total} constraint "
                 "validation(s) failed; those constraints are in place but existing rows "
                 "were not checked")
            _write_run_results(env, ctx, "apply", "partial", results, started)
            return 1
        _out(f"Apply complete: {len(groups)} change(s)")
        final = "success"
        if _get(plan, "steps") and not args.skip_convergence_check:
            if not _converged(env, ctx, manifest, selection, conn):
                final = "not_converged"
        _write_run_results(env, ctx, "apply", final, results, started)
        return 0 if final == "success" else 1
    finally:
        conn.close()


def _resolve_modes(env, ctx, manifest, selection):
    capabilities = _get(_get(ctx, "dialect"), "capabilities")
    modes = {}
    for uid, node in _get(manifest, "nodes").items():
        if _get(node, "resource_type") != "entity":
            continue
        if selection is not None and uid not in selection:
            continue
        resolved = env.dialect_core.resolve_enforcement(node, capabilities, strict=False)
        modes[uid] = _get(resolved, "modes")
    return modes


def _cmd_test(env, args):
    started = time.monotonic()
    ctx = _context(env, args)
    manifest = _compile(env, ctx)
    if manifest is None:
        return 1
    selection = _selection(env, manifest, args, None)
    modes = _resolve_modes(env, ctx, manifest, selection)
    dialect = _get(ctx, "dialect")

    if args.fixtures:
        cf = env.constraint_fixtures
        try:
            fixtures = cf.load_fixtures(_get(ctx, "project_dir"),
                                        _get(_get(ctx, "project"), "fixture_paths"), manifest)
        except cf.FixtureError as exc:
            for message in _get(exc, "messages"):
                _err(message)
            return 1
        if not fixtures:
            _out("No fixtures found.")
            return 0
        conn = _connect(env, ctx)
        try:
            run = cf.run_fixtures(fixtures, manifest, modes, conn, dialect, select=selection,
                                  repo_root=env.repo_root)
        finally:
            conn.close()
        for result in _get(run, "results"):
            status = _get(result, "status")
            name = _get(result, "name")
            message = _get(result, "message")
            if status == "pass":
                _out(f"PASS {name} ({message})")
            elif status == "fail":
                _out(f"FAIL {name}: {message}")
            else:
                _out(f"ERROR {name}: {message}")
        summary = _get(run, "summary")
        _out(f"Fixtures: {_get(summary, 'pass')} passed, {_get(summary, 'fail')} failed, "
             f"{_get(summary, 'error')} errored")
        run_status = _get(run, "status")
        _write_run_results(env, ctx, "test", run_status,
                           [_as_dict(r) for r in _get(run, "results")], started)
        return 1 if run_status == "fail" else 0

    it = env.integrity_tests
    tests = it.build_tests(manifest, modes, dialect, select=selection,
                           include_native=args.all, repo_root=env.repo_root)
    conn = _connect(env, ctx)
    try:
        run = it.run_tests(tests, conn, dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    for result in _get(run, "results"):
        status = _get(result, "status")
        name = _get(result, "name")
        if status == "pass":
            _out(f"PASS {name}")
        elif status == "fail":
            _out(f"FAIL {name} ({_get(result, 'failures')} violating rows)")
        else:
            _out(f"ERROR {name}: {_get(result, 'message')}")
    summary = _get(run, "summary")
    _out(f"Tests: {_get(summary, 'pass')} passed, {_get(summary, 'fail')} failed, "
         f"{_get(summary, 'error')} errored")
    run_status = _get(run, "status")
    _write_run_results(env, ctx, "test", run_status,
                       [_as_dict(r) for r in _get(run, "results")], started)
    return 1 if run_status == "fail" else 0


def _cmd_unlock(env, args):
    ctx = _context(env, args)
    conn = _connect(env, ctx)
    try:
        count = env.deploy_executor.release_lock(
            conn, _get(ctx, "dialect"), _audit_schema(ctx),
            _get(_get(ctx, "project"), "name"), _get(_get(ctx, "target"), "target_name"),
            repo_root=env.repo_root)
    finally:
        conn.close()
    _out(f"Released {count} lock(s)")
    return 0


_VERBS = {
    "debug": _cmd_debug,
    "plan": _cmd_plan,
    "apply": _cmd_apply,
    "test": _cmd_test,
    "unlock": _cmd_unlock,
}


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _exit_code(exc):
    names = {cls.__name__ for cls in type(exc).__mro__}
    if names & {"ConfigError", "SelectorError"}:
        return 3
    if "ConnectionFailed" in names:
        return 4
    if names & {"PolicyRefused", "LockHeld"}:
        return 2
    return 1


def _main(argv, repo_root):
    if not argv or argv[0] not in _VERBS:
        sys.stderr.write(_USAGE)
        return 3
    verb = argv[0]
    env = _Env(repo_root)
    parser = _build_parser(verb, env.compile_task)
    args = parser.parse_args(argv[1:])
    if getattr(args, "preflight", False) and getattr(args, "offline", False):
        _err("--preflight needs a connection; it cannot be combined with --offline")
        return 3
    return _VERBS[verb](env, args)


def main(argv, *, repo_root=None):
    try:
        return _main(list(argv), repo_root)
    except _UsageExit as exc:
        return exc.code
    except Exception as exc:  # noqa: BLE001 - no exception escapes main
        _err(f"error: {exc}")
        return _exit_code(exc)
