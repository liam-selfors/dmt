"""dmt docs and erd verbs: generate/serve the docs site and export the ERD."""

import argparse
import importlib.util
import os
import sys

USAGE = (
    "usage: dmt docs generate [common] [--with-plan] [--dbt-manifest FILE] [--catalog] [--title TEXT]\n"
    "       dmt docs serve [common] [--host HOST] [--port N] [--open]\n"
    "       dmt erd export [common] --format mermaid|dbml|plantuml|dot|svg "
    "[--column-mode all|keys|none] [--select S ...] [--exclude S ...] [--out FILE]\n"
)

FORMATS = ["mermaid", "dbml", "plantuml", "dot", "svg"]
COLUMN_MODES = ["all", "keys", "none"]


class _UsageError(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _UsageError(message)


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


# ---------------------------------------------------------------- loading

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


def _load(slug, name, repo_root):
    directory = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            directory = candidate
    if directory is None:
        directory = os.path.join(_tool_root() or "", "gen", slug)
    flat = os.path.join(directory, name + ".py")
    package = os.path.join(directory, name, "__init__.py")
    if os.path.isfile(flat):
        path = flat
        spec = importlib.util.spec_from_file_location(name, path)
    else:
        path = package
        spec = importlib.util.spec_from_file_location(
            name, path, submodule_search_locations=[os.path.dirname(path)])
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------- parsing

def _flatten(values):
    if values is None:
        return None
    out = []
    for group in values:
        out.extend(group)
    return out


def _build_parser(verb, sub, compile_task):
    parser = _Parser(prog="dmt %s %s" % (verb, sub), allow_abbrev=False)
    compile_task.add_common_arguments(parser)
    if (verb, sub) == ("docs", "generate"):
        parser.add_argument("--with-plan", action="store_true", dest="with_plan")
        parser.add_argument("--dbt-manifest", dest="dbt_manifest")
        parser.add_argument("--catalog", action="store_true")
        parser.add_argument("--title")
    elif (verb, sub) == ("docs", "serve"):
        parser.add_argument("--host")
        parser.add_argument("--port", type=int)
        parser.add_argument("--open", action="store_true")
    else:
        parser.add_argument("--format", required=True, choices=FORMATS)
        parser.add_argument("--column-mode", dest="column_mode", choices=COLUMN_MODES)
        parser.add_argument("-s", "--select", nargs="+", action="append")
        parser.add_argument("--exclude", nargs="+", action="append")
        parser.add_argument("--out")
    return parser


# ---------------------------------------------------------------- main

def main(argv, *, repo_root=None):
    argv = list(argv)
    known = {("docs", "generate"), ("docs", "serve"), ("erd", "export")}
    if len(argv) < 2 or (argv[0], argv[1]) not in known:
        sys.stderr.write(USAGE)
        return 3
    verb, sub = argv[0], argv[1]
    compile_task = _load("compile-task", "compile_task", repo_root)
    parser = _build_parser(verb, sub, compile_task)
    try:
        args = parser.parse_args(argv[2:])
    except _UsageError as exc:
        sys.stderr.write(parser.format_usage())
        sys.stderr.write("%s: error: %s\n" % (parser.prog, exc))
        return 3

    try:
        ctx = compile_task.build_context(
            args, needs_target=(sub != "serve"), repo_root=repo_root)
    except Exception as exc:
        sys.stderr.write("%s\n" % exc)
        return 3

    if sub == "serve":
        return _serve(args, ctx, repo_root)

    outcome = compile_task.compile_context(ctx, repo_root=repo_root)
    compile_task.print_diagnostics(_get(outcome, "diagnostics") or [], sys.stderr)
    if not _get(outcome, "ok"):
        return 1
    manifest = _get(outcome, "manifest")

    if sub == "generate":
        return _generate(args, ctx, manifest, repo_root)
    return _export(args, manifest, repo_root)


def _generate(args, ctx, manifest, repo_root):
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
        keys = sorted(_get(n, "relation_key") for n in (_get(graph, "nodes") or []))
        dbt_links = dbt_importer.link(lineage, keys)

    if args.catalog:
        connectors = _load("connectors", "connectors", repo_root)
        introspector = _load("catalog-introspector", "catalog_introspector", repo_root)
        target = _get(ctx, "target")
        try:
            connection = connectors.connect(target, repo_root=repo_root)
        except connectors.ConnectionFailed as exc:
            sys.stderr.write("%s\n" % exc)
            return 4
        with connection:
            schemas = introspector.schemas_for(manifest)
            catalog = introspector.introspect(
                connection, _get(ctx, "dialect"), schemas,
                database=_get(target, "database"), repo_root=repo_root)
        introspector.write_catalog(catalog, target_dir, repo_root=repo_root)

    docs_site = _load("docs-site", "docs_site", repo_root)
    out_dir = os.path.join(target_dir, "docs")
    docs_site.generate(manifest, out_dir, plan=plan, dbt_links=dbt_links,
                       title=args.title, repo_root=repo_root)
    sys.stdout.write("Docs written to %s\n" % os.path.join(out_dir, "index.html"))
    return 0


def _serve(args, ctx, repo_root):
    docs_dir = os.path.join(_get(ctx, "target_dir"), "docs")
    if not os.path.isfile(os.path.join(docs_dir, "index.html")):
        sys.stderr.write("no docs found: run dmt docs generate\n")
        return 3
    docs_server = _load("docs-server", "docs_server", repo_root)
    docs_server.run(
        docs_dir,
        host=args.host or "127.0.0.1",
        port=args.port if args.port is not None else 8080,
        open_browser=args.open,
    )
    return 0


def _export(args, manifest, repo_root):
    erd_graph = _load("erd-graph", "erd_graph", repo_root)
    graph = erd_graph.build_graph(manifest)
    select = _flatten(args.select)
    exclude = _flatten(args.exclude)
    if select is not None or exclude is not None:
        selector_engine = _load("selector-engine", "selector_engine", repo_root)
        try:
            ids = set(selector_engine.select(manifest, select, exclude, repo_root=repo_root))
        except selector_engine.SelectorError as exc:
            sys.stderr.write("%s\n" % exc)
            return 3
        nodes = [n for n in (_get(graph, "nodes") or []) if _get(n, "id") in ids]
        edges = [e for e in (_get(graph, "edges") or [])
                 if _get(e, "source") in ids and _get(e, "target") in ids]
        if isinstance(graph, dict):
            graph = dict(graph)
        else:
            graph = dict(vars(graph))
        graph["nodes"] = nodes
        graph["edges"] = edges

    exporters = _load("erd-exporters", "erd_exporters", repo_root)
    text = exporters.export(graph, args.format, column_mode=args.column_mode or "all",
                            repo_root=repo_root)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        sys.stdout.write("Wrote %s\n" % args.out)
    else:
        sys.stdout.write(text)
    return 0
