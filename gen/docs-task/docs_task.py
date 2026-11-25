"""dmt docs and erd verbs: generate/serve the docs site and export the ERD."""

import argparse
import importlib.util
import os
import sys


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


def _dep_dir(slug, repo_root):
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            return cand
    return os.path.join(_tool_root(), "gen", slug)


def _load(slug, name, repo_root):
    base = _dep_dir(slug, repo_root)
    flat = os.path.join(base, name + ".py")
    if os.path.isfile(flat):
        path = flat
        search = None
    else:
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.join(base, name)]
    existing = sys.modules.get(name)
    if existing is not None:
        efile = getattr(existing, "__file__", None)
        if efile and os.path.realpath(efile) == os.path.realpath(path):
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _UsageError(message)


def _build_parser(compile_task):
    parser = _Parser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True)

    docs = verbs.add_parser("docs", allow_abbrev=False)
    docs_sub = docs.add_subparsers(dest="subcommand", required=True)

    gen = docs_sub.add_parser("generate", allow_abbrev=False)
    compile_task.add_common_arguments(gen)
    gen.add_argument("--with-plan", dest="with_plan", action="store_true")
    gen.add_argument("--dbt-manifest", dest="dbt_manifest", default=None)
    gen.add_argument("--catalog", dest="catalog", action="store_true")
    gen.add_argument("--title", dest="title", default=None)

    serve = docs_sub.add_parser("serve", allow_abbrev=False)
    compile_task.add_common_arguments(serve)
    serve.add_argument("--host", dest="host", default=None)
    serve.add_argument("--port", dest="port", type=int, default=None)
    serve.add_argument("--open", dest="open", action="store_true")

    erd = verbs.add_parser("erd", allow_abbrev=False)
    erd_sub = erd.add_subparsers(dest="subcommand", required=True)

    exp = erd_sub.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument("--format", dest="format", required=True,
                     choices=["mermaid", "dbml", "plantuml", "dot", "svg"])
    exp.add_argument("--column-mode", dest="column_mode", default=None,
                     choices=["all", "keys", "none"])
    exp.add_argument("--select", "-s", dest="select", nargs="+",
                     action="extend", default=None)
    exp.add_argument("--exclude", dest="exclude", nargs="+",
                     action="extend", default=None)
    exp.add_argument("--out", dest="out", default=None)
    return parser


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _compile(compile_task, args, repo_root):
    ctx = compile_task.build_context(args, needs_target=True, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    return ctx, outcome


def _docs_generate(compile_task, args, repo_root):
    ctx, outcome = _compile(compile_task, args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    manifest = _get(outcome, "manifest")
    target_dir = _get(ctx, "target_dir")

    plan = None
    if args.with_plan:
        plan_path = os.path.join(target_dir, "plan.json")
        if not os.path.isfile(plan_path):
            print("no plan found: run dmt plan", file=sys.stderr)
            return 1
        planner = _load("migration-planner", "migration_planner", repo_root)
        plan = planner.plan_to_dict(planner.read_plan(plan_path))

    dbt_links = None
    if args.dbt_manifest:
        dbt_importer = _load("dbt-importer", "dbt_importer", repo_root)
        erd_graph = _load("erd-graph", "erd_graph", repo_root)
        lineage = dbt_importer.read_dbt_manifest(args.dbt_manifest)
        graph = erd_graph.build_graph(manifest)
        keys = [_get(n, "relation_key") for n in (_get(graph, "nodes") or [])]
        dbt_links = dbt_importer.link(lineage, keys)

    if args.catalog:
        connectors = _load("connectors", "connectors", repo_root)
        introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
        target = _get(ctx, "target")
        schemas = introspector.schemas_for(manifest)
        with connectors.connect(target, repo_root=repo_root) as conn:
            catalog = introspector.introspect(
                conn, _get(ctx, "dialect"), schemas,
                database=_get(target, "database"), repo_root=repo_root)
        introspector.write_catalog(catalog, target_dir, repo_root=repo_root)

    docs_site = _load("docs-site", "docs_site", repo_root)
    docs_dir = os.path.join(target_dir, "docs")
    docs_site.generate(manifest, docs_dir, plan=plan, dbt_links=dbt_links,
                       title=args.title, repo_root=repo_root)
    print("Docs written to %s" % os.path.join(docs_dir, "index.html"))
    return 0


def _docs_serve(compile_task, args, repo_root):
    ctx = compile_task.build_context(args, needs_target=False, repo_root=repo_root)
    docs_dir = os.path.join(_get(ctx, "target_dir"), "docs")
    if not os.path.isfile(os.path.join(docs_dir, "index.html")):
        print("no docs found: run dmt docs generate", file=sys.stderr)
        return 3
    docs_server = _load("docs-server", "docs_server", repo_root)
    docs_server.run(docs_dir,
                    host=args.host or "127.0.0.1",
                    port=args.port if args.port is not None else 8080,
                    open_browser=args.open)
    return 0


def _erd_export(compile_task, args, repo_root):
    ctx, outcome = _compile(compile_task, args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    manifest = _get(outcome, "manifest")

    erd_graph = _load("erd-graph", "erd_graph", repo_root)
    built = erd_graph.build_graph(manifest)
    nodes = list(_get(built, "nodes") or [])
    edges = list(_get(built, "edges") or [])

    if args.select is not None or args.exclude is not None:
        selector_engine = _load("selector-engine", "selector_engine", repo_root)
        selected = set(selector_engine.select(
            manifest, args.select, args.exclude, repo_root=repo_root))
        nodes = [n for n in nodes if _get(n, "id") in selected]
        edges = [e for e in edges
                 if _get(e, "source") in selected and _get(e, "target") in selected]

    graph = {
        "nodes": nodes,
        "edges": edges,
        "subject_areas": _get(built, "subject_areas"),
        "schemas": _get(built, "schemas"),
        "packages": _get(built, "packages"),
    }

    erd_exporters = _load("erd-exporters", "erd_exporters", repo_root)
    text = erd_exporters.export(graph, args.format,
                                column_mode=args.column_mode or "all",
                                repo_root=repo_root)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print("Wrote %s" % args.out)
    else:
        sys.stdout.write(text)
    return 0


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _run(argv, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    args = _build_parser(compile_task).parse_args(argv)
    if args.verb == "erd":
        return _erd_export(compile_task, args, repo_root)
    if args.subcommand == "generate":
        return _docs_generate(compile_task, args, repo_root)
    return _docs_serve(compile_task, args, repo_root)


def main(argv, *, repo_root=None):
    try:
        return _run(list(argv), repo_root)
    except _UsageError:
        return 3
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else 3
    except Exception as e:
        names = {c.__name__ for c in type(e).__mro__}
        print("error: %s" % e, file=sys.stderr)
        if "ConnectionFailed" in names:
            return 4
        if "ConfigError" in names or "SelectorError" in names:
            return 3
        return 1
