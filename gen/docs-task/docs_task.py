"""Docs Task: the dmt `docs` and `erd` verbs."""

import argparse
import importlib.util
import os
import sys


_FORMATS = ["mermaid", "dbml", "plantuml", "dot", "svg"]
_COLUMN_MODES = ["all", "keys", "none"]


# ---------------------------------------------------------------------------
# Dependency loading
# ---------------------------------------------------------------------------

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    base = os.path.join(repo_root, "gen", slug) if repo_root else ""
    if not os.path.isdir(base):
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
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _Exit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write("%s: error: %s\n" % (self.prog, message))
        raise _Exit(3)

    def exit(self, status=0, message=None):
        raise _Exit(status)


def _build_parser(ct):
    root = _Parser(prog="dmt", allow_abbrev=False)
    verbs = root.add_subparsers(dest="verb", required=True)

    docs = verbs.add_parser("docs", allow_abbrev=False)
    docs_sub = docs.add_subparsers(dest="subcommand", required=True)

    gen = docs_sub.add_parser("generate", allow_abbrev=False)
    ct.add_common_arguments(gen)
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
    ct.add_common_arguments(serve)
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
    erd_sub = erd.add_subparsers(dest="subcommand", required=True)

    exp = erd_sub.add_parser("export", allow_abbrev=False)
    ct.add_common_arguments(exp)
    exp.add_argument(
        "--format", choices=_FORMATS, required=True,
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

    return root


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _compile(ct, args, repo_root):
    ctx = ct.build_context(args, needs_target=True, repo_root=repo_root)
    outcome = ct.compile_context(ctx, repo_root=repo_root)
    ct.print_diagnostics(_get(outcome, "diagnostics"), sys.stderr)
    return ctx, outcome


def _docs_generate(ct, args, repo_root):
    ctx, outcome = _compile(ct, args, repo_root)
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
        planner = _load("migration-planner", repo_root)
        plan = planner.plan_to_dict(planner.read_plan(plan_path))

    dbt_links = None
    if args.dbt_manifest:
        dbt = _load("dbt-importer", repo_root)
        erd_graph = _load("erd-graph", repo_root)
        graph = erd_graph.build_graph(manifest)
        relation_keys = [_get(n, "relation_key") for n in _get(graph, "nodes")]
        lineage = dbt.read_dbt_manifest(args.dbt_manifest)
        dbt_links = dbt.link(lineage, relation_keys)

    if args.catalog:
        connectors = _load("connectors", repo_root)
        introspector = _load("catalog-introspector", repo_root)
        target = _get(ctx, "target")
        with connectors.connect(target, repo_root=repo_root) as conn:
            catalog = introspector.introspect(
                conn, _get(ctx, "dialect"), introspector.schemas_for(manifest),
                database=_get(target, "database"), repo_root=repo_root)
        introspector.write_catalog(catalog, target_dir, repo_root=repo_root)

    site = _load("docs-site", repo_root)
    out_dir = os.path.join(target_dir, "docs")
    site.generate(manifest, out_dir, plan=plan, dbt_links=dbt_links,
                  title=args.title, repo_root=repo_root)
    sys.stdout.write("Docs written to %s\n" % os.path.join(out_dir, "index.html"))
    return 0


def _docs_serve(ct, args, repo_root):
    ctx = ct.build_context(args, needs_target=False, repo_root=repo_root)
    docs_dir = os.path.join(_get(ctx, "target_dir"), "docs")
    if not os.path.isfile(os.path.join(docs_dir, "index.html")):
        sys.stderr.write("no docs found: run dmt docs generate\n")
        return 3
    server = _load("docs-server", repo_root)
    server.run(docs_dir, host=args.host or "127.0.0.1",
               port=args.port or 8080, open_browser=args.open)
    return 0


def _erd_export(ct, args, repo_root):
    ctx, outcome = _compile(ct, args, repo_root)
    if not _get(outcome, "ok"):
        return 1
    manifest = _get(outcome, "manifest")
    selector = _load("selector-engine", repo_root)
    selected = set(selector.select(manifest, args.select, args.exclude,
                                   repo_root=repo_root))
    erd_graph = _load("erd-graph", repo_root)
    graph = erd_graph.build_graph(manifest)
    filtered = {
        "nodes": [n for n in _get(graph, "nodes") if _get(n, "id") in selected],
        "edges": [e for e in _get(graph, "edges")
                  if _get(e, "source") in selected and _get(e, "target") in selected],
        "subject_areas": _get(graph, "subject_areas"),
        "schemas": _get(graph, "schemas"),
        "packages": _get(graph, "packages"),
    }
    exporters = _load("erd-exporters", repo_root)
    text = exporters.export(filtered, args.format,
                            column_mode=args.column_mode or "all",
                            repo_root=repo_root)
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
    ct = _load("compile-task", repo_root)
    try:
        args = _build_parser(ct).parse_args(list(argv))
    except _Exit as exc:
        return exc.status
    handler = _HANDLERS[(args.verb, args.subcommand)]
    try:
        return handler(ct, args, repo_root)
    except Exception as exc:
        sys.stderr.write("error: %s\n" % exc)
        names = {cls.__name__ for cls in type(exc).__mro__}
        return 4 if "ConnectionFailed" in names else 3
