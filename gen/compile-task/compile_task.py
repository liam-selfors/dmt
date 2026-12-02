"""dmt compile task: model-only verbs and the shared task setup."""

import argparse
import importlib.util
import json
import os
import shutil
import sys
from dataclasses import dataclass, field
from typing import Any, List

import yaml


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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
            return d
        d = parent


def _load_dep(slug, name, repo_root):
    base = os.path.join(repo_root, "gen", slug) if repo_root else None
    if base is None or not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", slug)
    pkg_init = os.path.join(base, name, "__init__.py")
    if os.path.isfile(pkg_init):
        path = pkg_init
        search = [os.path.dirname(pkg_init)]
    else:
        path = os.path.join(base, name + ".py")
        search = None
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

@dataclass
class Context:
    project: Any = None
    target: Any = None
    dialect: Any = None
    project_dir: str = None
    target_dir: str = None


@dataclass
class CompileOutcome:
    manifest: Any = None
    diagnostics: List[Any] = field(default_factory=list)
    ok: bool = False


# ---------------------------------------------------------------------------
# Argument parsing
# ---------------------------------------------------------------------------

class _ParserExit(Exception):
    def __init__(self, status):
        super().__init__(status)
        self.status = status


class _Parser(argparse.ArgumentParser):
    def exit(self, status=0, message=None):
        if message:
            sys.stderr.write(message)
        raise _ParserExit(status)


def _parse_vars(text):
    try:
        value = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise argparse.ArgumentTypeError("invalid YAML: %s" % exc)
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("must be a YAML mapping")
    return value


def add_common_arguments(parser):
    parser.add_argument(
        "--project-dir", dest="project_dir", metavar="DIR", default=".",
        help="Directory holding dmt_project.yml (default: the current directory)")
    parser.add_argument(
        "--profiles-dir", dest="profiles_dir", metavar="DIR", default=None,
        help="Directory holding profiles.yml (default: DMT_PROFILES_DIR, the project "
             "directory, ~/.dmt, then ~/.dbt)")
    parser.add_argument(
        "--target", dest="target", metavar="NAME", default=None,
        help="Target of the profile to use (default: DMT_TARGET, then the profile's target)")
    parser.add_argument(
        "--vars", dest="vars", metavar="YAML", type=_parse_vars, default=None,
        help="Project variables as a YAML mapping, e.g. '{region: eu}'")
    parser.add_argument(
        "--log-format", dest="log_format", choices=["text", "json"], default=None,
        help="Log output format: text or json")
    parser.add_argument(
        "--log-level", dest="log_level", metavar="LEVEL",
        choices=["debug", "info", "warn", "error"], default="info",
        help="Lowest log level shown: debug, info, warn or error (default: info)")


def _add_selection(parser, state):
    parser.add_argument(
        "--select", "-s", dest="select", metavar="S", nargs="+", action="append",
        help="Include the nodes these selectors match (repeatable)")
    parser.add_argument(
        "--exclude", dest="exclude", metavar="S", nargs="+", action="append",
        help="Leave out the nodes these selectors match (repeatable)")
    if state:
        parser.add_argument(
            "--state", dest="state", metavar="DIR", default=None,
            help="Directory holding a previous manifest.json, compared by state: selectors")


def _build_parser():
    parser = _Parser(prog="dmt", allow_abbrev=False)
    sub = parser.add_subparsers(dest="verb", metavar="VERB", required=True)

    p = sub.add_parser("parse", allow_abbrev=False)
    add_common_arguments(p)

    p = sub.add_parser("compile", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p, state=True)

    p = sub.add_parser("ls", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p, state=True)
    p.add_argument(
        "--output", dest="output", choices=["name", "id", "path", "json"], default="name",
        help="Output format: name (default), id, path or json")

    p = sub.add_parser("lint", allow_abbrev=False)
    add_common_arguments(p)
    _add_selection(p, state=False)

    p = sub.add_parser("deps", allow_abbrev=False)
    add_common_arguments(p)
    p.add_argument(
        "--upgrade", dest="upgrade", action="store_true",
        help="Ignore package-lock.yml and resolve every package again")

    p = sub.add_parser("clean", allow_abbrev=False)
    add_common_arguments(p)

    sub.add_parser("schema", allow_abbrev=False)
    return parser


def _flatten(groups):
    if not groups:
        return None
    return [s for group in groups for s in group]


# ---------------------------------------------------------------------------
# Shared setup
# ---------------------------------------------------------------------------

def build_context(args, *, needs_target=True, repo_root=None):
    pc = _load_dep("project-config", "project_config", repo_root)
    logging_mod = _load_dep("dmt-logging", "dmt_logging", repo_root)

    project = pc.load_project(os.path.abspath(args.project_dir), cli_vars=args.vars)
    project_dir = os.path.abspath(_get(project, "project_dir"))
    target_dir = os.path.join(project_dir, _get(project, "target_path"))

    logging_mod.configure(
        fmt=args.log_format or os.environ.get("DMT_LOG_FORMAT"),
        level=args.log_level,
        stream=sys.stderr,
        log_path=os.path.join(target_dir, "dmt.log"),
    )

    target = None
    dialect = None
    if needs_target:
        target = pc.load_target(project, profiles_dir=args.profiles_dir,
                                target=args.target, repo_root=repo_root)
        registry = _load_dep("dialect-registry", "dialect_registry", repo_root)
        dialect = registry.get_dialect(
            _get(target, "type"),
            quoting=_get(project, "quoting")["identifier"],
            repo_root=repo_root)
        defaults = _get(project, "defaults")
        for key in ("schema", "audit_schema"):
            if defaults.get(key) is None:
                defaults[key] = _get(target, "schema")

    return Context(project=project, target=target, dialect=dialect,
                   project_dir=project_dir, target_dir=target_dir)


def compile_context(ctx, *, repo_root=None):
    mc = _load_dep("model-compiler", "model_compiler", repo_root)
    dc = _load_dep("dialect-core", "dialect_core", repo_root)

    result = mc.compile_project(ctx.project, ctx.target, repo_root=repo_root)
    manifest = _get(result, "manifest")
    diagnostics = list(_get(result, "diagnostics") or [])

    if manifest is not None:
        adapter = _get(ctx.target, "type")
        strict = _get(ctx.project, "defaults")["strict_constraints"]
        capabilities = _get(ctx.dialect, "capabilities")
        for uid, node in (_get(manifest, "nodes") or {}).items():
            if _get(node, "resource_type") != "entity":
                continue
            path = _get(node, "original_file_path")
            options = (_get(node, "physical") or {}).get(adapter, {})
            for msg in ctx.dialect.validate_physical(options):
                diagnostics.append(mc.Diagnostic(
                    severity="error", code="E301",
                    message="physical.%s: %s" % (adapter, msg),
                    path=path, line=None, node=uid))
            resolved = dc.resolve_enforcement(node, capabilities, strict=strict)
            for msg in _get(resolved, "errors") or []:
                diagnostics.append(mc.Diagnostic(
                    severity="error", code="E302", message=msg,
                    path=path, line=None, node=uid))

    ok = not any(_get(d, "severity") == "error" for d in diagnostics)
    return CompileOutcome(manifest=manifest if ok else None,
                          diagnostics=diagnostics, ok=ok)


def print_diagnostics(diagnostics, stream):
    errors = [d for d in diagnostics if _get(d, "severity") == "error"]
    warnings = [d for d in diagnostics if _get(d, "severity") == "warning"]
    for d in errors + warnings:
        stream.write(str(d) + "\n")
    stream.write("%d error(s), %d warning(s)\n" % (len(errors), len(warnings)))


# ---------------------------------------------------------------------------
# Verbs
# ---------------------------------------------------------------------------

def _cmd_parse(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    mfl = _load_dep("model-file-loader", "model_file_loader", repo_root)
    ms = _load_dep("model-schema", "model_schema", repo_root)
    try:
        docs = mfl.load_all(ctx.project, repo_root=repo_root)
    except mfl.LoadError as exc:
        print(str(exc))
        print("Parsed 0 model file(s)")
        return 1
    failed = False
    for doc in docs:
        rel_path = _get(_get(doc, "ref"), "rel_path")
        for issue in ms.validate(_get(doc, "data")):
            failed = True
            line = mfl.line_of(doc, _get(issue, "pointer"))
            print("%s:%s: error E102: %s" % (rel_path, line, _get(issue, "message")))
    print("Parsed %d model file(s)" % len(docs))
    return 1 if failed else 0


def _cmd_compile(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    print_diagnostics(outcome.diagnostics, sys.stdout)
    if not outcome.ok:
        return 1
    mt = _load_dep("manifest-types", "manifest_types", repo_root)
    os.makedirs(ctx.target_dir, exist_ok=True)
    mt.write_manifest(outcome.manifest, os.path.join(ctx.target_dir, "manifest.json"))
    nodes = list((_get(outcome.manifest, "nodes") or {}).values())
    entities = sum(1 for n in nodes if _get(n, "resource_type") == "entity")
    sources = sum(1 for n in nodes if _get(n, "resource_type") == "source")
    rels = sum(len(_get(n, "foreign_keys") or []) for n in nodes)
    print("Compiled %d entities, %d sources, %d relationships" % (entities, sources, rels))
    return 0


def _cmd_ls(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stderr)
        return 1
    se = _load_dep("selector-engine", "selector_engine", repo_root)
    previous = None
    if args.state:
        sc = _load_dep("state-compare", "state_compare", repo_root)
        previous = sc.load_state(args.state, repo_root=repo_root)
    try:
        selected = se.select(outcome.manifest, _flatten(args.select),
                             _flatten(args.exclude), previous=previous,
                             repo_root=repo_root)
    except se.SelectorError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    nodes = _get(outcome.manifest, "nodes")
    if args.output == "json":
        rows = []
        for uid in selected:
            node = nodes[uid]
            rows.append({"unique_id": uid, "name": _get(node, "name"),
                         "schema": _get(node, "schema"),
                         "resource_type": _get(node, "resource_type"),
                         "path": _get(node, "original_file_path")})
        print(json.dumps(rows, indent=2))
        return 0
    field_of = {"name": "name", "id": "unique_id", "path": "original_file_path"}[args.output]
    for uid in selected:
        print(_get(nodes[uid], field_of))
    return 0


def _cmd_lint(args, repo_root):
    ctx = build_context(args, repo_root=repo_root)
    outcome = compile_context(ctx, repo_root=repo_root)
    if not outcome.ok:
        print_diagnostics(outcome.diagnostics, sys.stderr)
        return 1
    se = _load_dep("selector-engine", "selector_engine", repo_root)
    ml = _load_dep("model-linter", "model_linter", repo_root)
    try:
        selected = set(se.select(outcome.manifest, _flatten(args.select),
                                 _flatten(args.exclude), repo_root=repo_root))
    except se.SelectorError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    try:
        findings = ml.lint(outcome.manifest, _get(ctx.project, "lint"))
    except ml.LintConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    errors = 0
    warnings = 0
    for f in findings:
        if _get(f, "node") not in selected:
            continue
        severity = _get(f, "severity")
        column = _get(f, "column")
        where = _get(f, "node") + ("." + column if column else "")
        print("%s %s %s: %s" % (severity, _get(f, "rule"), where, _get(f, "message")))
        errors += severity == "error"
        warnings += severity == "warn"
    print("%d error(s), %d warning(s)" % (errors, warnings))
    return 1 if errors else 0


def _cmd_deps(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    pm = _load_dep("package-manager", "package_manager", repo_root)
    try:
        installed = pm.install(ctx.project, upgrade=args.upgrade, repo_root=repo_root)
    except pm.PackageError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    if not installed:
        print("No packages to install")
        return 0
    for pkg in installed:
        commit = _get(pkg, "commit")
        print("Installed %s (%s%s)" % (_get(pkg, "name"), _get(pkg, "kind"),
                                       " " + commit if commit else ""))
    return 0


def _cmd_clean(args, repo_root):
    ctx = build_context(args, needs_target=False, repo_root=repo_root)
    packages_dir = os.path.join(ctx.project_dir, _get(ctx.project, "packages_install_path"))
    for path in (ctx.target_dir, packages_dir):
        if os.path.isdir(path):
            shutil.rmtree(path)
            print("Removed %s" % path)
    return 0


def _cmd_schema(args, repo_root):
    ms = _load_dep("model-schema", "model_schema", repo_root)
    print(json.dumps(ms.json_schema(), indent=2))
    return 0


_VERBS = {
    "parse": _cmd_parse,
    "compile": _cmd_compile,
    "ls": _cmd_ls,
    "lint": _cmd_lint,
    "deps": _cmd_deps,
    "clean": _cmd_clean,
    "schema": _cmd_schema,
}


def main(argv, *, repo_root=None):
    parser = _build_parser()
    try:
        args = parser.parse_args(list(argv))
    except _ParserExit as exc:
        return 0 if exc.status == 0 else 3
    pc = _load_dep("project-config", "project_config", repo_root)
    try:
        return _VERBS[args.verb](args, repo_root)
    except pc.ConfigError as exc:
        print(str(exc), file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
