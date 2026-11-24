"""Integrity tests: one count-of-violating-rows query per constraint."""

import importlib.util
import os
import sys
from dataclasses import dataclass, field


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _module_file(directory, module_name):
    flat = os.path.join(directory, module_name + ".py")
    if os.path.isfile(flat):
        return flat
    return os.path.join(directory, module_name, "__init__.py")


def _load_dependency(repo_root, slug, module_name):
    directory = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            directory = candidate
    if directory is None:
        directory = os.path.join(_tool_root() or "", "gen", slug)
    path = os.path.realpath(_module_file(directory, module_name))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@dataclass
class IntegrityTest:
    name: str
    unique_id: str
    kind: str
    constraint: str
    mode: str
    sql: str


@dataclass
class TestResult(IntegrityTest):
    status: str
    failures: int
    sample: list
    message: str


@dataclass
class TestRun:
    results: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    status: str = "pass"


def _find_constraint(node, kind, name, dialect):
    if kind == "primary_key":
        candidates = [_get(node, "primary_key")]
    elif kind == "unique":
        candidates = list(_get(node, "unique_keys"))
    elif kind == "foreign_key":
        candidates = list(_get(node, "foreign_keys"))
    else:
        candidates = list(_get(node, "checks")) + list(dialect.accepted_value_checks(node))
    for candidate in candidates:
        if candidate is not None and _get(candidate, "name") == name:
            return candidate
    return None


def build_tests(manifest, modes, dialect, *, select=None, include_native=False, repo_root=None):
    dialect_core = _load_dependency(repo_root, "dialect-core", "dialect_core")
    dialect.bind(manifest)
    tests = []
    for unique_id, node in _get(manifest, "nodes").items():
        if _get(node, "resource_type") != "entity":
            continue
        if select is not None and unique_id not in select:
            continue
        node_name = _get(node, "name")
        resolved = dialect_core.resolve_enforcement(node, dialect.capabilities)
        kinds = _get(resolved, "kinds")
        for constraint_name, mode in modes.get(unique_id, {}).items():
            if mode == "native" and not include_native:
                continue
            kind = kinds[constraint_name]
            constraint = _find_constraint(node, kind, constraint_name, dialect)
            tests.append(IntegrityTest(
                name="%s__%s__%s" % (kind, node_name, constraint_name),
                unique_id=unique_id,
                kind=kind,
                constraint=constraint_name,
                mode=mode,
                sql=dialect.integrity_query(node, kind, constraint),
            ))
        if include_native:
            for column in _get(node, "columns"):
                if _get(column, "nullable"):
                    continue
                column_name = _get(column, "name")
                tests.append(IntegrityTest(
                    name="not_null__%s__%s" % (node_name, column_name),
                    unique_id=unique_id,
                    kind="not_null",
                    constraint=column_name,
                    mode="native",
                    sql=dialect.integrity_query(node, "not_null", column),
                ))
    tests.sort(key=lambda t: (t.unique_id, t.name))
    return tests


def run_tests(tests, connection, dialect, *, sample_size=5):
    results = []
    for test in tests:
        base = dict(name=test.name, unique_id=test.unique_id, kind=test.kind,
                    constraint=test.constraint, mode=test.mode, sql=test.sql)
        try:
            rows = connection.query(dialect.count_query(test.sql))
            count = int(rows[0]["dmt_count"])
            if count == 0:
                result = TestResult(status="pass", failures=0, sample=[], message="", **base)
            else:
                sample = list(connection.query(dialect.limit_query(test.sql, sample_size)))
                result = TestResult(status="fail", failures=count, sample=sample,
                                    message="%d violating rows" % count, **base)
        except Exception as exc:
            result = TestResult(status="error", failures=0, sample=[], message=str(exc), **base)
        results.append(result)
    summary = {"pass": 0, "fail": 0, "error": 0}
    for result in results:
        summary[result.status] += 1
    status = "pass" if all(r.status == "pass" for r in results) else "fail"
    return TestRun(results=results, summary=summary, status=status)
