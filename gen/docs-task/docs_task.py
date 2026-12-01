"""dmt docs / erd verbs: generate and serve the docs site, export the ERD."""

import argparse
import importlib.util
import os
import sys


_DEFAULT_HOST = "127.0.0.1"
_DEFAULT_PORT = 8080


class _ParseExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _ParseExit(3)

    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParseExit(status)


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load(slug, name, repo_root):
    base = os.path.join(repo_root or "", "gen", slug)
    if not (repo_root and os.path.isdir(base)):
        base = os.path.join(_tool_root(), "gen", slug)
    pkg = os.path.join(base, name, "__init__.py")
    is_pkg = os.path.isfile(pkg)
    path = pkg if is_pkg else os.path.join(base, name + ".py")
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path,
        submodule_search_locations=[os.path.dirname(path)] if is_pkg else None)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _build_parser(compile_task):
    parser = _Parser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True)

    docs = verbs.add_parser("docs", allow_abbrev=False)
    docs_sub = docs.add_subparsers(dest="subcommand", required=True)

    gen = docs_sub.add_parser("generate", allow_abbrev=False)
    compile_task.add_common_arguments(gen)
    gen.add_argument("--with-plan", dest="with_plan", action="store_true",
                     help="Overlay target/plan.json on the diagram and add a Changes tab")
    gen.add_argument("--dbt-manifest", dest="dbt_manifest", metavar="FILE",
                     help="Link entities to the dbt sources and models in this manifest.json")
    gen.add_argument("--catalog", dest="catalog", action="store_true",
                     help="Introspect the target and write target/catalog.json")
    gen.add_argument("--title", dest="title", metavar="TEXT",
                     help='Page title (default: the project name and "data model")')

    serve = docs_sub.add_parser("serve", allow_abbrev=False)
    compile_task.add_common_arguments(serve)
    serve.add_argument("--host", dest="host", metavar="HOST", default=_DEFAULT_HOST,
                       help="Address to listen on (default: 127.0.0.1)")
    serve.add_argument("--port", dest="port", metavar="N", type=int, default=_DEFAULT_PORT,
                       help="Port to listen on (default: 8080)")
    serve.add_argument("--open", dest="open", action="store_true",
                       help="Open the site in a web browser")

    erd = verbs.add_parser("erd", allow_abbrev=False)
    erd_sub = erd.add_subparsers(dest="subcommand", required=True)

    exp = erd_sub.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument("--format", dest="format", required=True,
                     choices=["mermaid", "dbml", "plantuml", "dot", "svg"],
                     help="Diagram format: mermaid, dbml, plantuml, dot or svg")
    exp.add_argument("--column-mode", dest="column_mode", default="all",
                     choices=["all", "keys", "none"],
                     help="Columns shown: all (default), keys or none")
    exp.add_argument("--select", "-s", dest="select", nargs="+", action="append",
                     metavar="S",
                     help="Include the entities these selectors match (repeatable)")
    exp.add_argument("--exclude", dest="exclude", nargs="+", action="append",
                     metavar="S",
                     help="Leave out the entities these selectors match (repeatable)")
    exp.add_argument("--out", dest="out", metavar="FILE",
                     help="Write the diagram to FILE instead of stdout")
    return parser


def _compile(compile_task, args, repo_root):
    ctx = compile_task.build_context(args, needs_target=True, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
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
            sys.stderr.write("no plan found: run dmt plan\n")
            return 1
        planner = _load("migration-planner", "migration_planner", repo_root)
        plan = planner.plan_to_dict(planner.read_plan(plan_path))

    dbt_links = None
    if args.dbt_manifest:
        dbt_importer = _load("dbt-importer", "dbt_importer", repo_root)
        erd_graph = _load("erd-graph", "erd_graph", repo_root)
        lineage = dbt_importer.read_dbt_manifest(args.dbt_manifest)
        graph = erd_graph.build_graph(manifest)
        keys = sorted(_get(n, "relation_key") for n in _get(graph, "nodes"))
        dbt_links = dbt_importer.link(lineage, keys)

    if args.catalog:
        introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
        connectors = _load("connectors", "connectors", repo_root)
        target = _get(ctx, "target")
        schemas = introspector.schemas_for(manifest)
        conn = connectors.connect(target, repo_root=repo_root)
        with conn:
            catalog = introspector.introspect(
                conn, _get(ctx, "dialect"), schemas,
                database=_get(target, "database"), repo_root=repo_root)
        introspector.write_catalog(catalog, target_dir, repo_root=repo_root)

    docs_site = _load("docs-site", "docs_site", repo_root)
    out_dir = os.path.join(target_dir, "docs")
    docs_site.generate(manifest, out_dir, plan=plan, dbt_links=dbt_links,
                       title=args.title, repo_root=repo_root)
    sys.stdout.write("Docs written to %s/index.html\n" % out_dir)
    return 0


def _docs_serve(compile_task, args, repo_root):
    ctx = compile_task.build_context(args, needs_target=False, repo_root=repo_root)
    directory = os.path.join(_get(ctx, "target_dir"), "docs")
    if not os.path.isfile(os.path.join(directory, "index.html")):
        sys.stderr.write("no docs found: run dmt docs generate\n")
        return 3
    docs_server = _load("docs-server", "docs_server", repo_root)
    docs_server.run(directory, host=args.host, port=args.port, open_browser=args.open)
    return 0


def _flatten(groups):
    return [s for group in (groups or []) for s in group] or None


def _erd_export(compile_task, args, repo_root):
    ctx, outcome = _compile(compile_task, args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    manifest = _get(outcome, "manifest")
    selector_engine = _load("selector-engine", "selector_engine", repo_root)
    erd_graph = _load("erd-graph", "erd_graph", repo_root)
    erd_exporters = _load("erd-exporters", "erd_exporters", repo_root)

    selected = set(selector_engine.select(
        manifest, _flatten(args.select), _flatten(args.exclude), repo_root=repo_root))
    graph = erd_graph.build_graph(manifest)
    restricted = {
        "nodes": [n for n in _get(graph, "nodes") if _get(n, "id") in selected],
        "edges": [e for e in _get(graph, "edges")
                  if _get(e, "source") in selected and _get(e, "target") in selected],
        "subject_areas": _get(graph, "subject_areas"),
        "schemas": _get(graph, "schemas"),
        "packages": _get(graph, "packages"),
    }
    text = erd_exporters.export(restricted, args.format,
                                column_mode=args.column_mode, repo_root=repo_root)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        sys.stdout.write("Wrote %s\n" % args.out)
    else:
        sys.stdout.write(text)
    return 0


_HANDLERS = {
    ("docs", "generate"): _docs_generate,
    ("docs", "serve"): _docs_serve,
    ("erd", "export"): _erd_export,
}


def main(argv, *, repo_root=None):
    compile_task = _load("compile-task", "compile_task", repo_root)
    parser = _build_parser(compile_task)
    try:
        args = parser.parse_args(list(argv))
    except _ParseExit as exc:
        return exc.status
    handler = _HANDLERS[(args.verb, args.subcommand)]
    try:
        return handler(compile_task, args, repo_root)
    except Exception as exc:  # noqa: BLE001 -- no exception escapes main
        sys.stderr.write("error: %s\n" % exc)
        names = {cls.__name__ for cls in type(exc).__mro__}
        if "ConnectionFailed" in names:
            return 4
        return 3
