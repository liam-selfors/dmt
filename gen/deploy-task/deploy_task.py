"""dmt deploy task: the verbs that touch a warehouse (debug, plan, apply, test, unlock)."""

import argparse
import dataclasses
import importlib.util
import json
import os
import re
import sys
import time

_VERBS = ("debug", "plan", "apply", "test", "unlock")
_USAGE = "usage: dmt {debug,plan,apply,test,unlock} [options]"
_SECRET_PARTS = ("password", "passphrase", "secret", "token", "keyfile_json", "private_key", "dsn")
_EXIT_CODES = {
    "ConfigError": 3,
    "SelectorError": 3,
    "ConnectionFailed": 4,
    "PolicyRefused": 2,
    "LockHeld": 2,
}
_BLOCKING_KINDS = {
    "rebuild_table",
    "rename_table",
    "rename_column",
    "drop_column",
    "alter_column_type",
    "alter_column_nullable",
}
_TEMPLATE_OPEN = re.compile(r"\{[{%#]")

_HELP = {
    "select": "Include the entities these selectors match (repeatable)",
    "exclude": "Leave out the entities these selectors match (repeatable)",
    "state": "Read the previous manifest from DIR/manifest.json instead of the audit table",
    "offline": "Plan against an empty catalog without connecting",
    "detailed_exitcode": "Exit 2 when the plan has changes and 0 when it has none (1 still means an error)",
    "preflight": "Count existing rows that violate each constraint the plan would enforce, and stop before applying if any do",
    "skip_convergence_check": "Do not re-plan after a successful apply to confirm nothing is left to change",
    "allow_destructive": "Allow steps that drop or rebuild objects or narrow types",
    "plan": "Apply this saved plan.json, refused when it is stale",
    "break_lock": "Release a stale deploy lock before applying",
    "all": "Also test constraints the target enforces natively, and NOT NULL columns",
    "sample_size": "Violating rows to report per failing test (default: 5)",
    "fixtures": "Run the project's constraint fixtures instead of the integrity tests",
}


# --------------------------------------------------------------------------- helpers


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _as_dict(obj):
    if isinstance(obj, dict):
        return dict(obj)
    return dataclasses.asdict(obj)


def _exit_code(exc):
    for cls in type(exc).__mro__:
        if cls.__name__ in _EXIT_CODES:
            return _EXIT_CODES[cls.__name__]
    return 1


def _is(exc, *names):
    return any(cls.__name__ in names for cls in type(exc).__mro__)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _dep(name, repo_root):
    slug = name.replace("_", "-")
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _template_escape(text):
    return _TEMPLATE_OPEN.sub(lambda m: "{{ '" + m.group(0) + "' }}", text)


def _column(node, name):
    return next(
        (c for c in _get(node, "columns") if _get(c, "name").lower() == name.lower()),
        None,
    )


def _secret(key):
    lowered = key.lower()
    return any(part in lowered for part in _SECRET_PARTS)


def _profiles_dir(args, project_dir):
    given = getattr(args, "profiles_dir", None) or os.environ.get("DMT_PROFILES_DIR")
    if given:
        return os.path.abspath(given)
    for d in (project_dir, os.path.expanduser("~/.dmt"), os.path.expanduser("~/.dbt")):
        if os.path.isfile(os.path.join(d, "profiles.yml")):
            return d
    return project_dir


def _print_plan_error(exc):
    if not _is(exc, "PlanError"):
        raise exc
    for message in _get(exc, "messages"):
        print(message, file=sys.stderr)
    return 1


def _print_refusals(refusals):
    for r in refusals:
        if r["path"]:
            print(f"{r['path']}: error {r['code']}: {r['message']}", file=sys.stderr)
        else:
            print(f"error {r['code']}: {r['message']}", file=sys.stderr)


def _run_results(command, status, results, elapsed_seconds, repo_root):
    mt = _dep("manifest_types", repo_root)
    return {
        "metadata": mt.new_metadata(),
        "command": command,
        "status": status,
        "elapsed_seconds": elapsed_seconds,
        "results": results,
    }


def run_results(command, status, results, elapsed_seconds):
    return _run_results(command, status, results, elapsed_seconds, None)


# --------------------------------------------------------------------------- argument parsing


class _UsageError(Exception):
    pass


class _ParserExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write(f"{self.prog}: error: {message}\n")
        raise _UsageError(message)

    def exit(self, status=0, message=None):
        raise _ParserExit(status)


def _positive_int(text):
    n = int(text)
    if n < 1:
        raise ValueError(text)
    return n


def _parser(verb, cc):
    p = _Parser(prog="dmt " + verb, allow_abbrev=False)
    cc.add_common_arguments(p)
    if verb in ("plan", "apply", "test"):
        p.add_argument("--select", "-s", dest="select", metavar="S", nargs="+",
                       action="extend", default=None, help=_HELP["select"])
        p.add_argument("--exclude", dest="exclude", metavar="S", nargs="+",
                       action="extend", default=None, help=_HELP["exclude"])
    if verb in ("plan", "apply"):
        p.add_argument("--state", metavar="DIR", default=None, help=_HELP["state"])
    if verb == "plan":
        p.add_argument("--offline", action="store_true", help=_HELP["offline"])
        p.add_argument("--detailed-exitcode", action="store_true", help=_HELP["detailed_exitcode"])
    if verb in ("plan", "apply"):
        p.add_argument("--preflight", action="store_true", help=_HELP["preflight"])
    if verb == "apply":
        p.add_argument("--skip-convergence-check", action="store_true",
                       help=_HELP["skip_convergence_check"])
        p.add_argument("--allow-destructive", action="store_true", help=_HELP["allow_destructive"])
        p.add_argument("--plan", metavar="FILE", default=None, help=_HELP["plan"])
        p.add_argument("--break-lock", action="store_true", help=_HELP["break_lock"])
    if verb == "test":
        p.add_argument("--all", action="store_true", help=_HELP["all"])
    if verb in ("plan", "apply", "test"):
        p.add_argument("--sample-size", metavar="N", type=_positive_int, default=None,
                       help=_HELP["sample_size"])
    if verb == "test":
        p.add_argument("--fixtures", action="store_true", help=_HELP["fixtures"])
    return p


# --------------------------------------------------------------------------- environment


class _Env:
    def __init__(self, args, cc, repo_root):
        self.args = args
        self.cc = cc
        self.rr = repo_root
        self.start = time.monotonic()
        self.ctx = cc.build_context(args, repo_root=repo_root)
        self.project = _get(self.ctx, "project")
        self.target = _get(self.ctx, "target")
        self.dialect = _get(self.ctx, "dialect")
        self.project_dir = _get(self.ctx, "project_dir")
        self.target_dir = _get(self.ctx, "target_dir")

    def dep(self, name):
        return _dep(name, self.rr)

    @property
    def audit_schema(self):
        return _get(_get(self.project, "defaults"), "audit_schema") or _get(self.target, "schema")

    def compile(self):
        outcome = self.cc.compile_context(self.ctx, repo_root=self.rr)
        if not _get(outcome, "ok"):
            self.cc.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
            return None
        return _get(outcome, "manifest")

    def state(self):
        if self.args.state:
            return self.dep("state_compare").load_state(self.args.state, repo_root=self.rr)
        return None

    def selection(self, manifest, state):
        if not (self.args.select or self.args.exclude):
            return None
        return self.dep("selector_engine").select(
            manifest, self.args.select, self.args.exclude, previous=state, repo_root=self.rr
        )

    def connect(self):
        return self.dep("connectors").connect(self.target, repo_root=self.rr)

    def catalog(self, manifest, conn):
        ci = self.dep("catalog_introspector")
        return ci.introspect(
            conn,
            self.dialect,
            ci.schemas_for(manifest, extra=[]),
            database=_get(self.target, "database"),
            repo_root=self.rr,
        )

    def build_plan(self, manifest, select, state, conn):
        if conn is None:
            catalog = self.dep("manifest_types").Manifest()
            previous = state
        else:
            catalog = self.catalog(manifest, conn)
            if self.args.state:
                previous = state
            else:
                previous = self.dep("deploy_executor").read_previous(
                    conn,
                    self.dialect,
                    self.audit_schema,
                    _get(self.project, "name"),
                    _get(self.target, "target_name"),
                    repo_root=self.rr,
                )
        p = self.dep("migration_planner").plan(
            manifest, catalog, self.dialect, previous=previous, select=select, repo_root=self.rr
        )
        return p, catalog

    def write_results(self, command, status, results):
        doc = _run_results(command, status, results, time.monotonic() - self.start, self.rr)
        os.makedirs(self.target_dir, exist_ok=True)
        with open(os.path.join(self.target_dir, "run_results.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2, default=str)
            f.write("\n")

    def write_refusal_plan(self, plan, refusals):
        mt = self.dep("manifest_types")
        doc = {
            "metadata": mt.new_metadata(),
            "project_name": _get(plan, "project_name"),
            "target_name": _get(plan, "target_name"),
            "adapter_type": _get(plan, "adapter_type"),
            "refusals": refusals,
        }
        os.makedirs(self.target_dir, exist_ok=True)
        sql_path = os.path.join(self.target_dir, "plan.sql")
        if os.path.exists(sql_path):
            os.remove(sql_path)
        with open(os.path.join(self.target_dir, "plan.json"), "w", encoding="utf-8") as f:
            json.dump(doc, f, indent=2)
            f.write("\n")


# --------------------------------------------------------------------------- refusals


def _refusal(code, relation_key, column, desired, message):
    return {
        "code": code,
        "relation_key": relation_key,
        "column": column,
        "path": _get(desired, "original_file_path"),
        "message": message,
    }


def _refusals(env, plan, manifest, catalog, conn):
    mt = env.dep("manifest_types")
    dialect = env.dialect
    nodes = _get(manifest, "nodes")
    cat_nodes = _get(catalog, "nodes")
    steps = _get(plan, "steps")
    cat_index = {mt.relation_key(n).lower(): n for n in cat_nodes.values()}

    def cat_of(node):
        rk = mt.relation_key(node)
        found = cat_index.get(rk.lower())
        renamed = _get(node, "renamed_from")
        if found is None and renamed:
            found = cat_index.get((rk.rsplit(".", 1)[0] + "." + renamed).lower())
        return found

    def step_target(step):
        desired = nodes.get(_get(step, "unique_id"))
        if desired is not None:
            return desired, cat_of(desired)
        return None, cat_index.get(_get(step, "relation_key").lower())

    refusals = []

    # E501: required columns added to tables that have rows.
    seen = set()
    has_rows = {}
    for step in steps:
        for reason in _get(step, "reasons"):
            if _get(reason, "kind") != "add_column":
                continue
            if not _get(_get(reason, "detail"), "requires_empty_table"):
                continue
            desired, cat = step_target(step)
            col_name = _get(reason, "column")
            if _get(_column(desired, col_name), "identity"):
                continue
            rk = mt.relation_key(desired)
            key = (rk.lower(), col_name.lower())
            if key in seen:
                continue
            seen.add(key)
            cat_rk = mt.relation_key(cat).lower()
            if cat_rk not in has_rows:
                sql = dialect.limit_query(f"SELECT 1 AS dmt_row FROM {dialect.relation(cat)}", 1)
                has_rows[cat_rk] = bool(conn.query(sql))
            if has_rows[cat_rk]:
                refusals.append(_refusal(
                    "E501", rk, col_name, desired,
                    f"Cannot add {rk}.{col_name}: the table has rows, and the column is not "
                    "nullable and has no default. Give it a default, or add it as nullable, "
                    "fill it, and then set nullable: false.",
                ))

    # E502: changes DuckDB refuses while a foreign key depends on the table.
    if _get(_get(dialect, "capabilities"), "index_blocks_alter"):
        dropped = set()
        for step in steps:
            if _get(step, "kind") == "drop_table":
                dropped.add(_get(step_target(step)[1], "unique_id"))
        desired_by_cat = {}
        for n in nodes.values():
            c = cat_of(n)
            if c is not None:
                desired_by_cat[_get(c, "unique_id")] = n
        refs_to = {}
        own = {}
        for r_node in cat_nodes.values():
            r_uid = _get(r_node, "unique_id")
            for fk in _get(r_node, "foreign_keys"):
                ref = _get(fk, "ref_unique_id")
                if ref == r_uid:
                    continue
                refs_to.setdefault(ref, []).append((r_node, fk))
                own.setdefault(r_uid, []).append(fk)

        def fk_name(r_node, fk, t_uid):
            cols = [c.lower() for c in _get(fk, "columns")]
            for dfk in _get(desired_by_cat.get(_get(r_node, "unique_id")), "foreign_keys") or []:
                if [c.lower() for c in _get(dfk, "columns")] == cols and _get(
                    cat_of(nodes.get(_get(dfk, "ref_unique_id"))), "unique_id"
                ) == t_uid:
                    return _get(dfk, "name")
            return _get(fk, "name")

        seen_fk = set()
        for step in steps:
            rebuild = _get(step, "kind") == "rebuild_table"
            for reason in _get(step, "reasons"):
                kind = "rebuild_table" if rebuild else _get(reason, "kind")
                column = None if rebuild else _get(reason, "column")
                desired = nodes.get(_get(step, "unique_id"))
                blocks = kind in _BLOCKING_KINDS or (
                    kind == "add_column" and not _get(_column(desired, column), "nullable")
                )
                if not blocks:
                    continue
                desired, cat = step_target(step)
                t_uid = _get(cat, "unique_id")
                rk = mt.relation_key(desired) if desired is not None else mt.relation_key(cat)
                for r_node, fk in refs_to.get(t_uid, []):
                    r_uid = _get(r_node, "unique_id")
                    if r_uid in dropped:
                        continue
                    key = (t_uid, r_uid, _get(fk, "name"))
                    if key in seen_fk:
                        continue
                    seen_fk.add(key)
                    d_ref = desired_by_cat.get(r_uid)
                    ref_node = d_ref if d_ref is not None else r_node
                    ref_rk = mt.relation_key(ref_node)
                    name = fk_name(r_node, fk, t_uid)
                    refusals.append(_refusal(
                        "E502", rk, column, desired,
                        f"Cannot change {rk}: the foreign key {name} of {ref_rk} depends on it, "
                        "and DuckDB can't alter or rebuild a table that a foreign key depends on. "
                        "Set that key's enforcement to test (or remove it from the model), run "
                        f"dmt apply --select {_get(ref_node, 'name')} to rebuild {ref_rk} "
                        "without it, then plan again.",
                    ))
                if kind == "drop_column":
                    for fk in own.get(t_uid, []):
                        key = (t_uid, t_uid, _get(fk, "name"))
                        if key in seen_fk:
                            continue
                        seen_fk.add(key)
                        name = fk_name(cat, fk, _get(fk, "ref_unique_id"))
                        refusals.append(_refusal(
                            "E502", rk, column, desired,
                            f"Cannot drop {rk}.{column}: the table's foreign key {name} depends "
                            "on it, and DuckDB can't drop a column of a table that holds a "
                            "foreign key. Set that key's enforcement to test (or remove it from "
                            f"the model) and plan again: {rk} is then rebuilt without the key, "
                            "and the column dropped with it.",
                        ))
    return refusals


# --------------------------------------------------------------------------- preflight


def _preflight(env, plan, manifest, catalog, conn):
    mt = env.dep("manifest_types")
    it = env.dep("integrity_tests")
    nodes = _get(manifest, "nodes")
    enforcement = _get(plan, "enforcement")
    targets = set()
    for step in _get(plan, "steps"):
        uid = _get(step, "unique_id")
        kind = _get(step, "kind")
        if kind == "add_constraint":
            for reason in _get(step, "reasons"):
                name = _get(reason, "constraint")
                if enforcement[uid].get(name) == "native":
                    targets.add((uid, name))
        elif kind == "alter_column_nullable":
            for reason in _get(step, "reasons"):
                if _get(_get(reason, "detail"), "nullable") is False:
                    targets.add((uid, _get(reason, "column")))
        elif kind == "rebuild_table":
            for name, mode in enforcement[uid].items():
                if mode == "native":
                    targets.add((uid, name))
            for col in _get(nodes[uid], "columns"):
                if not _get(col, "nullable"):
                    targets.add((uid, _get(col, "name")))
    cat_keys = {mt.relation_key(n).lower() for n in _get(catalog, "nodes").values()}
    entities = sorted({uid for uid, _ in targets if mt.relation_key(nodes[uid]).lower() in cat_keys})
    checked = {t for t in targets if t[0] in entities}
    tests = [
        t
        for t in it.build_tests(manifest, enforcement, env.dialect, select=entities,
                                include_native=True, repo_root=env.rr)
        if (_get(t, "unique_id"), _get(t, "constraint")) in checked
    ]
    run = it.run_tests(tests, conn, env.dialect, sample_size=env.args.sample_size or 5)
    results = _get(run, "results")
    violated = 0
    for r in results:
        rk = mt.relation_key(nodes[_get(r, "unique_id")])
        status = _get(r, "status")
        if status == "fail":
            violated += 1
            print(f"Preflight: {_get(r, 'failures')} existing rows violate {_get(r, 'constraint')} on {rk}")
            for row in _get(r, "sample"):
                print("  " + json.dumps(row, default=str))
        elif status == "error":
            print(f"Preflight: could not check {_get(r, 'constraint')} on {rk}: {_get(r, 'message')}")
    print(f"Preflight: {len(results)} constraint(s) checked, {violated} violated")
    return violated > 0


# --------------------------------------------------------------------------- verbs


def _debug(args, cc, rr):
    env = _Env(args, cc, rr)
    mt = env.dep("manifest_types")
    t = env.target
    lines = [
        f"dmt version: {mt.dmt_version()}",
        f"project: {_get(env.project, 'name')}",
        f"project directory: {env.project_dir}",
        f"profiles directory: {_profiles_dir(args, env.project_dir)}",
        f"profile: {_get(t, 'profile_name')}",
        f"target: {_get(t, 'target_name')}",
        f"  type: {_get(t, 'type')}",
        f"  schema: {_get(t, 'schema')}",
        f"  database: {_get(t, 'database')}",
        "  credentials:",
    ]
    for key, value in _get(t, "credentials").items():
        lines.append(f"    {key}: {'***' if _secret(key) else value}")
    print("\n".join(lines))
    sql = "SELECT 1 FROM DUAL" if _get(t, "type") == "oracle" else "SELECT 1"
    try:
        conn = env.connect()
        try:
            conn.query(sql)
        finally:
            conn.close()
    except Exception as exc:
        print(f"Connection test: FAILED {exc}")
        return 4
    print("Connection test: OK")
    return 0


def _plan(args, cc, rr):
    env = _Env(args, cc, rr)
    mp = env.dep("migration_planner")
    manifest = env.compile()
    if manifest is None:
        return 1
    state = env.state()
    select = env.selection(manifest, state)
    conn = None if args.offline else env.connect()
    try:
        try:
            plan, catalog = env.build_plan(manifest, select, state, conn)
        except Exception as exc:
            return _print_plan_error(exc)
        if conn is not None:
            refusals = _refusals(env, plan, manifest, catalog, conn)
            if refusals:
                _print_refusals(refusals)
                env.write_refusal_plan(plan, refusals)
                return 2
        mp.write_plan(plan, env.target_dir)
        text = mp.render_sql(plan)
        if text:
            print(text.rstrip("\n"))
        for warning in _get(plan, "warnings"):
            print(f"Warning: {warning}")
        steps = _get(plan, "steps")
        if steps:
            summary = _get(plan, "summary")
            print(f"Plan: {_get(summary, 'additive')} to add, {_get(summary, 'safe')} safe, "
                  f"{_get(summary, 'destructive')} destructive")
        else:
            print("No changes.")
        if args.preflight and _preflight(env, plan, manifest, catalog, conn):
            return 1
        return 2 if args.detailed_exitcode and steps else 0
    finally:
        if conn is not None:
            conn.close()


def _default_hint(group):
    for step in _get(group, "steps"):
        for reason in _get(step, "reasons"):
            detail = _get(reason, "detail")
            if (_get(reason, "kind") == "alter_column_default" and _get(detail, "sql") is True
                    and _get(detail, "from") is not None):
                q = json.dumps(_get(detail, "from"), ensure_ascii=False)
                return _template_escape("    write in the model: default: {sql: " + q + "}")
    return None


def _converge(env, manifest, select, conn):
    mp = env.dep("migration_planner")
    catalog = env.catalog(manifest, conn)
    fresh = mp.plan(manifest, catalog, env.dialect, previous=manifest, select=select,
                    repo_root=env.rr)
    steps = _get(fresh, "steps")
    if not steps:
        print("Converged: a fresh plan has no changes.")
        return False
    groups = mp.group_steps(steps)
    print(f"Apply did not converge: a fresh plan still has {len(groups)} change(s):")
    for g in groups:
        print(f"  {_get(g, 'label')} {_get(g, 'description')}")
        hint = _default_hint(g)
        if hint:
            print(hint)
    return True


def _apply(args, cc, rr):
    env = _Env(args, cc, rr)
    mp = env.dep("migration_planner")
    manifest = env.compile()
    if manifest is None:
        return 1
    state = env.state()
    select = env.selection(manifest, state)
    if args.plan:
        with open(args.plan, encoding="utf-8") as f:
            raw = json.load(f)
        if "refusals" in raw:
            _print_refusals(raw["refusals"])
            env.write_results("apply", "refused", [])
            return 2
    conn = env.connect()
    try:
        try:
            plan, catalog = env.build_plan(manifest, select, state, conn)
        except Exception as exc:
            return _print_plan_error(exc)
        refusals = _refusals(env, plan, manifest, catalog, conn)
        if refusals:
            _print_refusals(refusals)
            env.write_results("apply", "refused", [])
            return 2
        if args.plan:
            saved = mp.read_plan(args.plan)
            if [_get(s, "sql") for s in _get(saved, "steps")] != [_get(s, "sql") for s in _get(plan, "steps")]:
                print("plan is stale: re-run dmt plan", file=sys.stderr)
                env.write_results("apply", "refused", [])
                return 2
            plan = saved
        if args.preflight and _preflight(env, plan, manifest, catalog, conn):
            print("Apply refused: existing rows violate constraints the plan would enforce",
                  file=sys.stderr)
            env.write_results("apply", "refused", [])
            return 2
        try:
            result = env.dep("deploy_executor").apply(
                plan,
                conn,
                env.dialect,
                manifest=manifest,
                audit_schema=env.audit_schema,
                allow_destructive=args.allow_destructive,
                hooks_start=_get(env.project, "on_apply_start"),
                hooks_end=_get(env.project, "on_apply_end"),
                break_lock=args.break_lock,
                repo_root=rr,
            )
        except Exception as exc:
            if not _is(exc, "PolicyRefused", "LockHeld"):
                raise
            print(f"error: {exc}", file=sys.stderr)
            env.write_results("apply", "refused", [])
            return 2

        step_results = _get(result, "steps")
        by_index = {_get(s, "index"): s for s in step_results}
        steps = _get(plan, "steps")
        groups = mp.group_steps(steps)
        group_status = []
        for g in groups:
            statuses = {_get(by_index.get(_get(s, "index")), "status") for s in _get(g, "steps")}
            status = next((st for st in ("error", "rolled_back", "skipped") if st in statuses),
                          "success")
            group_status.append((g, status))
            print(f"{_get(g, 'label')} {status} {_get(g, 'description')}")
        results = [
            {
                "index": _get(s, "index"),
                "kind": _get(s, "kind"),
                "unique_id": _get(s, "unique_id"),
                "status": _get(s, "status"),
                "message": _get(s, "message"),
                "duration_ms": _get(s, "duration_ms"),
                "sql": _get(s, "sql"),
            }
            for s in step_results
        ]
        outcome = _get(result, "status")
        if outcome == "error":
            failed = next(s for s in step_results if _get(s, "status") == "error")
            print(f"Apply failed at step {_get(failed, 'index')}: {_get(failed, 'message')}")
            env.write_results("apply", "error", results)
            return 1
        if outcome == "partial":
            validate = [st for g, st in group_status if _get(_get(g, "steps")[0], "phase") == "validate"]
            failed_count = sum(1 for st in validate if st != "success")
            print(f"Apply partly complete: {failed_count} of {len(validate)} constraint "
                  "validation(s) failed; those constraints are in place but existing rows "
                  "were not checked")
            env.write_results("apply", "partial", results)
            return 1
        print(f"Apply complete: {len(groups)} change(s)")
        status = "success"
        code = 0
        if steps and not args.skip_convergence_check and _converge(env, manifest, select, conn):
            status = "not_converged"
            code = 1
        env.write_results("apply", status, results)
        return code
    finally:
        conn.close()


def _fixtures(env, manifest, modes, select):
    cf = env.dep("constraint_fixtures")
    try:
        fixtures = cf.load_fixtures(env.project_dir, _get(env.project, "fixture_paths"), manifest)
    except Exception as exc:
        if not _is(exc, "FixtureError"):
            raise
        for message in _get(exc, "messages"):
            print(message, file=sys.stderr)
        return 1
    if not fixtures:
        print("No fixtures found.")
        return 0
    conn = env.connect()
    try:
        run = cf.run_fixtures(fixtures, manifest, modes, conn, env.dialect, select=select,
                              repo_root=env.rr)
    finally:
        conn.close()
    results = _get(run, "results")
    for r in results:
        status = _get(r, "status")
        if status == "pass":
            print(f"PASS {_get(r, 'name')} ({_get(r, 'message')})")
        elif status == "fail":
            print(f"FAIL {_get(r, 'name')}: {_get(r, 'message')}")
        else:
            print(f"ERROR {_get(r, 'name')}: {_get(r, 'message')}")
    summary = _get(run, "summary")
    print(f"Fixtures: {_get(summary, 'pass')} passed, {_get(summary, 'fail')} failed, "
          f"{_get(summary, 'error')} errored")
    env.write_results("test", _get(run, "status"), [_as_dict(r) for r in results])
    return 1 if _get(run, "status") == "fail" else 0


def _test(args, cc, rr):
    env = _Env(args, cc, rr)
    manifest = env.compile()
    if manifest is None:
        return 1
    select = env.selection(manifest, None)
    dc = env.dep("dialect_core")
    caps = _get(env.dialect, "capabilities")
    modes = {
        uid: _get(dc.resolve_enforcement(node, caps, strict=False), "modes")
        for uid, node in _get(manifest, "nodes").items()
        if _get(node, "resource_type") == "entity" and (select is None or uid in select)
    }
    if args.fixtures:
        return _fixtures(env, manifest, modes, select)
    it = env.dep("integrity_tests")
    conn = env.connect()
    try:
        tests = it.build_tests(manifest, modes, env.dialect, select=select,
                               include_native=args.all, repo_root=rr)
        run = it.run_tests(tests, conn, env.dialect, sample_size=args.sample_size or 5)
    finally:
        conn.close()
    results = _get(run, "results")
    for r in results:
        status = _get(r, "status")
        if status == "pass":
            print(f"PASS {_get(r, 'name')}")
        elif status == "fail":
            print(f"FAIL {_get(r, 'name')} ({_get(r, 'failures')} violating rows)")
        else:
            print(f"ERROR {_get(r, 'name')}: {_get(r, 'message')}")
    summary = _get(run, "summary")
    print(f"Tests: {_get(summary, 'pass')} passed, {_get(summary, 'fail')} failed, "
          f"{_get(summary, 'error')} errored")
    env.write_results("test", _get(run, "status"), [_as_dict(r) for r in results])
    return 1 if _get(run, "status") == "fail" else 0


def _unlock(args, cc, rr):
    env = _Env(args, cc, rr)
    conn = env.connect()
    try:
        n = env.dep("deploy_executor").release_lock(
            conn,
            env.dialect,
            env.audit_schema,
            _get(env.project, "name"),
            _get(env.target, "target_name"),
            repo_root=rr,
        )
    finally:
        conn.close()
    print(f"Released {n} lock(s)")
    return 0


_HANDLERS = {
    "debug": _debug,
    "plan": _plan,
    "apply": _apply,
    "test": _test,
    "unlock": _unlock,
}


def _run(argv, repo_root):
    if not argv or argv[0] not in _VERBS:
        print(_USAGE, file=sys.stderr)
        return 3
    verb = argv[0]
    cc = _dep("compile_task", repo_root)
    args = _parser(verb, cc).parse_args(argv[1:])
    if getattr(args, "preflight", False) and getattr(args, "offline", False):
        print("--preflight needs a connection; it cannot be combined with --offline",
              file=sys.stderr)
        return 3
    return _HANDLERS[verb](args, cc, repo_root)


def main(argv, *, repo_root=None):
    try:
        return _run(list(argv), repo_root)
    except _ParserExit as exc:
        return exc.status
    except _UsageError:
        return 3
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return _exit_code(exc)
