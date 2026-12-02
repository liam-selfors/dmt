"""dmt docs and erd verbs: docs generate, docs serve and erd export."""
import argparse
import difflib
import importlib.util
import os
import sys

_FORMATS = ["mermaid", "dbml", "plantuml", "dot", "svg"]
_COLUMN_MODES = ["all", "keys", "none"]


class _Usage(Exception):
    def __init__(self, parser, message):
        super().__init__(message)
        self.parser = parser
        self.message = message


class _Help(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _Usage(self, message)

    def exit(self, status=0, message=None):
        raise _Help()


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent


def _load(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        locations = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == path:
            return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=locations)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _build_parser(compile_task):
    parser = _Parser(prog="dmt", allow_abbrev=False)
    verbs = parser.add_subparsers(dest="verb", required=True)

    docs = verbs.add_parser("docs", allow_abbrev=False)
    docs_sub = docs.add_subparsers(dest="command", required=True)

    gen = docs_sub.add_parser("generate", allow_abbrev=False)
    compile_task.add_common_arguments(gen)
    gen.add_argument(
        "--with-plan", action="store_true",
        help="Overlay target/plan.json on the diagram and add a Changes tab")
    gen.add_argument(
        "--dbt-manifest", metavar="FILE",
        help="Link entities to the dbt sources and models in this manifest.json")
    gen.add_argument(
        "--catalog", action="store_true",
        help="Introspect the target and write target/catalog.json")
    gen.add_argument(
        "--title", metavar="TEXT",
        help='Page title (default: the project name and "data model")')

    serve = docs_sub.add_parser("serve", allow_abbrev=False)
    compile_task.add_common_arguments(serve)
    serve.add_argument(
        "--host", metavar="HOST",
        help="Address to listen on (default: 127.0.0.1)")
    serve.add_argument(
        "--port", metavar="N", type=int,
        help="Port to listen on (default: 8080)")
    serve.add_argument(
        "--open", action="store_true",
        help="Open the site in a web browser")

    erd = verbs.add_parser("erd", allow_abbrev=False)
    erd_sub = erd.add_subparsers(dest="command", required=True)

    exp = erd_sub.add_parser("export", allow_abbrev=False)
    compile_task.add_common_arguments(exp)
    exp.add_argument(
        "--format", required=True, choices=_FORMATS,
        help="Diagram format: mermaid, dbml, plantuml, dot or svg")
    exp.add_argument(
        "--column-mode", choices=_COLUMN_MODES,
        help="Columns shown: all (default), keys or none")
    exp.add_argument(
        "--select", "-s", nargs="+", action="extend", metavar="S",
        help="Include the entities these selectors match (repeatable)")
    exp.add_argument(
        "--exclude", nargs="+", action="extend", metavar="S",
        help="Leave out the entities these selectors match (repeatable)")
    exp.add_argument(
        "--out", metavar="FILE",
        help="Write the diagram to FILE instead of stdout")
    exp.add_argument(
        "--check", action="store_true",
        help="Write nothing; exit 1 with a diff when FILE differs from the diagram dmt would write")
    return parser


def _compile(compile_task, args, repo_root):
    ctx = compile_task.build_context(args, needs_target=True, repo_root=repo_root)
    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
    if not _get(outcome, "ok"):
        return ctx, None
    return ctx, _get(outcome, "manifest")


def _docs_generate(compile_task, args, repo_root):
    ctx, manifest = _compile(compile_task, args, repo_root)
    if manifest is None:
        return 1
    target_dir = _get(ctx, "target_dir")

    plan = None
    if args.with_plan:
        plan_path = os.path.join(target_dir, "plan.json")
        if not os.path.exists(plan_path):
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
        keys = [_get(node, "relation_key") for node in _get(graph, "nodes")]
        dbt_links = dbt_importer.link(lineage, keys)

    if args.catalog:
        connectors = _load("connectors", "connectors", repo_root)
        introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
        target = _get(ctx, "target")
        with connectors.connect(target, repo_root=repo_root) as connection:
            schemas = introspector.schemas_for(manifest)
            catalog = introspector.introspect(
                connection, _get(ctx, "dialect"), schemas,
                database=_get(target, "database"), repo_root=repo_root)
        introspector.write_catalog(catalog, target_dir, repo_root=repo_root)

    docs_site = _load("docs-site", "docs_site", repo_root)
    out_dir = os.path.join(target_dir, "docs")
    docs_site.generate(manifest, out_dir, plan=plan, dbt_links=dbt_links,
                       title=args.title, repo_root=repo_root)
    print(f"Docs written to {out_dir}/index.html")
    return 0


def _docs_serve(compile_task, args, repo_root):
    ctx = compile_task.build_context(args, needs_target=False, repo_root=repo_root)
    docs_dir = os.path.join(_get(ctx, "target_dir"), "docs")
    if not os.path.isfile(os.path.join(docs_dir, "index.html")):
        sys.stderr.write("no docs found: run dmt docs generate\n")
        return 3
    docs_server = _load("docs-server", "docs_server", repo_root)
    docs_server.run(docs_dir, host=args.host or "127.0.0.1",
                    port=args.port or 8080, open_browser=args.open)
    return 0


def _erd_export(compile_task, args, repo_root):
    if args.check and not args.out:
        sys.stderr.write("--check needs --out\n")
        return 3
    ctx, manifest = _compile(compile_task, args, repo_root)
    if manifest is None:
        return 1

    selector_engine = _load("selector-engine", "selector_engine", repo_root)
    selected = set(selector_engine.select(
        manifest, args.select, args.exclude, repo_root=repo_root))

    erd_graph = _load("erd-graph", "erd_graph", repo_root)
    graph = erd_graph.build_graph(manifest)
    filtered = dict(graph) if isinstance(graph, dict) else dict(vars(graph))
    filtered["nodes"] = [n for n in _get(graph, "nodes")
                         if _get(n, "id") in selected]
    filtered["edges"] = [e for e in _get(graph, "edges")
                         if _get(e, "source") in selected
                         and _get(e, "target") in selected]

    exporters = _load("erd-exporters", "erd_exporters", repo_root)
    text = exporters.export(filtered, args.format,
                            column_mode=args.column_mode or "all",
                            repo_root=repo_root)

    out = args.out
    if args.check:
        current = ""
        if os.path.exists(out):
            with open(out, "r", encoding="utf-8", newline="") as fh:
                current = fh.read()
        if current == text:
            print(f"{out} is up to date")
            return 0
        diff = difflib.unified_diff(
            current.splitlines(keepends=True), text.splitlines(keepends=True),
            fromfile=out, tofile=out + " (expected)")
        sys.stdout.write("".join(diff))
        sys.stderr.write(f"{out} is out of date: run dmt erd export without --check\n")
        return 1

    if out:
        with open(out, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        print(f"Wrote {out}")
    else:
        sys.stdout.write(text)
    return 0


def _run(argv, repo_root):
    compile_task = _load("compile-task", "compile_task", repo_root)
    parser = _build_parser(compile_task)
    args = parser.parse_args(argv)
    if args.verb == "docs":
        if args.command == "generate":
            return _docs_generate(compile_task, args, repo_root)
        return _docs_serve(compile_task, args, repo_root)
    return _erd_export(compile_task, args, repo_root)


def main(argv, *, repo_root=None):
    try:
        return _run(list(argv), repo_root)
    except _Help:
        return 0
    except _Usage as usage:
        usage.parser.print_usage(sys.stderr)
        sys.stderr.write(f"{usage.parser.prog}: error: {usage.message}\n")
        return 3
    except Exception as exc:
        names = {cls.__name__ for cls in type(exc).__mro__}
        sys.stderr.write(f"error: {exc}\n")
        if "ConnectionFailed" in names:
            return 4
        if "ConfigError" in names or "SelectorError" in names:
            return 3
        return 1
