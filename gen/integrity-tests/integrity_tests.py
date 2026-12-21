"""Integrity tests: one count-of-violating-rows query per untested constraint."""

import importlib.util
import os
import sys
from dataclasses import dataclass, field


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
            return None
        here = parent


def _module_file(directory, module_name):
    package_init = os.path.join(directory, module_name, "__init__.py")
    if os.path.isfile(package_init):
        return package_init
    return os.path.join(directory, module_name + ".py")


def _load_dependency(repo_root, slug, module_name):
    directory = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            directory = candidate
    if directory is None:
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(_module_file(directory, module_name))
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@dataclass
class IntegrityTest:
    name: str = None
    unique_id: str = None
    kind: str = None
    constraint: str = None
    mode: str = None
    sql: str = None


@dataclass
class TestResult:
    name: str = None
    unique_id: str = None
    kind: str = None
    constraint: str = None
    mode: str = None
    sql: str = None
    status: str = None
    failures: int = 0
    sample: list = field(default_factory=list)
    message: str = ""


@dataclass
class TestRun:
    results: list = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    status: str = None


def _constraint_objects(node, dialect):
    objects = {}
    primary_key = _get(node, "primary_key")
    if primary_key is not None:
        objects[_get(primary_key, "name")] = primary_key
    for group in ("unique_keys", "foreign_keys", "checks"):
        for item in _get(node, group) or []:
            objects[_get(item, "name")] = item
    for item in dialect.accepted_value_checks(node) or []:
        objects[_get(item, "name")] = item
    return objects


def build_tests(manifest, modes, dialect, *, select=None, include_native=False, repo_root=None):
    dialect_core = _load_dependency(repo_root, "dialect-core", "dialect_core")
    dialect.bind(manifest)
    tests = []
    nodes = _get(manifest, "nodes") or {}
    for unique_id, node in nodes.items():
        if _get(node, "resource_type") != "entity":
            continue
        if select is not None and unique_id not in select:
            continue
        entity_name = _get(node, "name")
        node_modes = modes.get(unique_id, {})
        resolved = dialect_core.resolve_enforcement(node, dialect.capabilities)
        kinds = _get(resolved, "kinds") or {}
        objects = _constraint_objects(node, dialect)
        for constraint_name, mode in node_modes.items():
            if mode == "native" and not include_native:
                continue
            kind = kinds[constraint_name]
            tests.append(IntegrityTest(
                name="%s__%s__%s" % (kind, entity_name, constraint_name),
                unique_id=unique_id,
                kind=kind,
                constraint=constraint_name,
                mode=mode,
                sql=dialect.integrity_query(node, kind, objects[constraint_name]),
            ))
        if include_native:
            for column in _get(node, "columns") or []:
                if _get(column, "nullable"):
                    continue
                column_name = _get(column, "name")
                tests.append(IntegrityTest(
                    name="not_null__%s__%s" % (entity_name, column_name),
                    unique_id=unique_id,
                    kind="not_null",
                    constraint=column_name,
                    mode="native",
                    sql=dialect.integrity_query(node, "not_null", column),
                ))
    tests.sort(key=lambda t: (t.unique_id, t.name))
    return tests


def _result(test, status, failures, sample, message):
    return TestResult(
        name=test.name,
        unique_id=test.unique_id,
        kind=test.kind,
        constraint=test.constraint,
        mode=test.mode,
        sql=test.sql,
        status=status,
        failures=failures,
        sample=sample,
        message=message,
    )


def run_tests(tests, connection, dialect, *, sample_size=5):
    results = []
    for test in tests:
        try:
            rows = connection.query(dialect.count_query(test.sql))
            count = int(_get(rows[0], "dmt_count"))
            if count == 0:
                results.append(_result(test, "pass", 0, [], ""))
            else:
                sample = connection.query(dialect.limit_query(test.sql, sample_size))
                results.append(_result(test, "fail", count, list(sample),
                                       "%d violating rows" % count))
        except Exception as exc:
            results.append(_result(test, "error", 0, [], str(exc)))
    summary = {"pass": 0, "fail": 0, "error": 0}
    for result in results:
        summary[result.status] += 1
    status = "pass" if all(r.status == "pass" for r in results) else "fail"
    return TestRun(results=results, summary=summary, status=status)
