"""Connectors: open a warehouse connection per adapter type behind one uniform interface."""

import importlib
import importlib.util
import os
import sys
import time

__all__ = ["connect", "driver_for", "Connection", "ConnectionFailed", "QueryError"]


_DRIVERS = {
    "duckdb": ("duckdb", "duckdb"),
    "postgres": ("psycopg", "psycopg"),
    "redshift": ("redshift_connector", "redshift_connector"),
    "snowflake": ("snowflake.connector", "snowflake-connector-python"),
    "bigquery": ("google.cloud.bigquery", "google-cloud-bigquery"),
    "databricks": ("databricks.sql", "databricks-sql-connector"),
    "sqlserver": ("pyodbc", "pyodbc"),
    "synapse": ("pyodbc", "pyodbc"),
    "fabric": ("pyodbc", "pyodbc"),
    "oracle": ("oracledb", "oracledb"),
}

_PLACEHOLDERS = {
    "duckdb": lambda i: "?",
    "sqlserver": lambda i: "?",
    "synapse": lambda i: "?",
    "fabric": lambda i: "?",
    "postgres": lambda i: "%s",
    "redshift": lambda i: "%s",
    "snowflake": lambda i: "%s",
    "oracle": lambda i: ":%d" % (i + 1),
    "bigquery": lambda i: "@p%d" % i,
    "databricks": lambda i: ":p%d" % i,
}

_ATTR_AUTOCOMMIT = ("postgres", "redshift", "databricks", "sqlserver", "synapse", "fabric", "oracle")


class ConnectionFailed(Exception):
    pass


class QueryError(Exception):
    def __init__(self, sql, message):
        super().__init__(message)
        self.sql = sql
        self.message = message


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent


_LOADED = {}


def _load_dep(repo_root, slug, module_name):
    rel = os.path.join("gen", slug)
    base = None
    if repo_root is not None and os.path.isdir(os.path.join(repo_root, rel)):
        base = os.path.join(repo_root, rel)
    if base is None:
        base = os.path.join(_tool_root(), rel)
    pkg_init = os.path.join(base, module_name, "__init__.py")
    if os.path.isfile(pkg_init):
        path = os.path.abspath(pkg_init)
        locations = [os.path.dirname(path)]
    else:
        path = os.path.abspath(os.path.join(base, module_name + ".py"))
        locations = None
    cached = _LOADED.get(path)
    if cached is not None:
        return cached
    existing = sys.modules.get(module_name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.abspath(existing_file) == path:
        _LOADED[path] = existing
        return existing
    spec = importlib.util.spec_from_file_location(
        module_name, path, submodule_search_locations=locations
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    _LOADED[path] = mod
    return mod


def driver_for(adapter_type):
    if adapter_type not in _DRIVERS:
        raise ValueError("unknown adapter type: %s" % adapter_type)
    return _DRIVERS[adapter_type][1]


def _val(creds, key, default=None):
    value = creds.get(key)
    return default if value is None else value


def _require(creds, adapter_type, *keys):
    for key in keys:
        if creds.get(key) is None:
            raise ConnectionFailed(
                "missing required key '%s' for the %s adapter" % (key, adapter_type)
            )


def _present(**kwargs):
    return {k: v for k, v in kwargs.items() if v is not None}


def _yes_no(flag):
    return "yes" if flag else "no"


def _check_keys(adapter_type, creds):
    if adapter_type == "postgres":
        if creds.get("dsn") is None:
            _require(creds, adapter_type, "host", "user")
    elif adapter_type == "redshift":
        if creds.get("iam"):
            _require(creds, adapter_type, "cluster_identifier", "db_user")
        else:
            _require(creds, adapter_type, "host", "user")
    elif adapter_type == "snowflake":
        _require(creds, adapter_type, "account", "user")
    elif adapter_type == "bigquery":
        method = _val(creds, "method", "oauth")
        if method == "service-account":
            _require(creds, adapter_type, "keyfile")
        elif method == "service-account-json":
            _require(creds, adapter_type, "keyfile_json")
    elif adapter_type == "databricks":
        _require(creds, adapter_type, "host", "http_path")
    elif adapter_type in ("sqlserver", "synapse", "fabric"):
        _require(creds, adapter_type, "server")
        auth = creds.get("authentication")
        if auth is None:
            _require(creds, adapter_type, "user", "password")
        elif auth == "ActiveDirectoryServicePrincipal":
            _require(creds, adapter_type, "client_id", "client_secret")
    elif adapter_type == "oracle":
        _require(creds, adapter_type, "user", "password")
        if creds.get("dsn") is None:
            _require(creds, adapter_type, "host", "service_name")


def _open_raw(adapter_type, mod, creds, db, timeout):
    if adapter_type == "duckdb":
        raw = mod.connect(
            database=_val(creds, "path", ":memory:"),
            read_only=bool(creds.get("read_only")),
        )
        for ext in creds.get("extensions") or []:
            raw.execute("INSTALL %s" % ext)
            raw.execute("LOAD %s" % ext)
        return raw
    if adapter_type == "postgres":
        dsn = creds.get("dsn")
        if dsn is not None:
            raw = mod.connect(dsn, application_name="dmt", connect_timeout=timeout, autocommit=True)
        else:
            raw = mod.connect(**_present(
                host=creds.get("host"),
                port=_val(creds, "port", 5432),
                user=creds.get("user"),
                password=creds.get("password"),
                dbname=db,
                sslmode=creds.get("sslmode"),
                application_name="dmt",
                connect_timeout=timeout,
                autocommit=True,
            ))
        return raw
    if adapter_type == "redshift":
        if creds.get("iam"):
            return mod.connect(**_present(
                iam=True,
                cluster_identifier=creds.get("cluster_identifier"),
                db_user=creds.get("db_user"),
                region=creds.get("region"),
                profile=creds.get("profile"),
                database=db,
                timeout=timeout,
            ))
        return mod.connect(**_present(
            host=creds.get("host"),
            port=_val(creds, "port", 5439),
            user=creds.get("user"),
            password=creds.get("password"),
            database=db,
            timeout=timeout,
        ))
    if adapter_type == "snowflake":
        return mod.connect(**_present(
            account=creds.get("account"),
            user=creds.get("user"),
            password=creds.get("password"),
            private_key_file=creds.get("private_key_path"),
            private_key_file_pwd=creds.get("private_key_passphrase"),
            authenticator=creds.get("authenticator"),
            role=creds.get("role"),
            warehouse=creds.get("warehouse"),
            database=db,
            login_timeout=timeout,
            autocommit=True,
            session_parameters={"QUERY_TAG": "dmt"},
        ))
    if adapter_type == "bigquery":
        method = _val(creds, "method", "oauth")
        project = creds.get("project")
        location = creds.get("location")
        if method == "service-account":
            return mod.Client.from_service_account_json(
                creds.get("keyfile"), project=project, location=location
            )
        if method == "service-account-json":
            return mod.Client.from_service_account_info(
                creds.get("keyfile_json"), project=project, location=location
            )
        return mod.Client(project=project, location=location)
    if adapter_type == "databricks":
        return mod.connect(**_present(
            server_hostname=creds.get("host"),
            http_path=creds.get("http_path"),
            access_token=creds.get("token"),
            client_id=creds.get("client_id"),
            client_secret=creds.get("client_secret"),
            catalog=db,
        ))
    if adapter_type in ("sqlserver", "synapse", "fabric"):
        parts = [
            "DRIVER={%s}" % _val(creds, "driver", "ODBC Driver 18 for SQL Server"),
            "SERVER=%s,%s" % (creds.get("server"), _val(creds, "port", 1433)),
            "DATABASE=%s" % db,
            "Encrypt=%s" % _yes_no(_val(creds, "encrypt", True)),
            "TrustServerCertificate=%s" % _yes_no(_val(creds, "trust_cert", False)),
        ]
        auth = creds.get("authentication")
        if auth is None:
            parts.append("UID=%s" % creds.get("user"))
            parts.append("PWD=%s" % creds.get("password"))
        else:
            parts.append("Authentication=%s" % auth)
            if auth == "ActiveDirectoryServicePrincipal":
                parts.append("UID=%s" % creds.get("client_id"))
                parts.append("PWD=%s" % creds.get("client_secret"))
        return mod.connect(";".join(parts), timeout=timeout)
    # oracle
    dsn = creds.get("dsn")
    if dsn is None:
        dsn = "%s:%s/%s" % (creds.get("host"), _val(creds, "port", 1521), creds.get("service_name"))
    return mod.connect(
        user=creds.get("user"),
        password=creds.get("password"),
        dsn=dsn,
        tcp_connect_timeout=timeout,
    )


def connect(target, *, repo_root=None):
    logging_mod = _load_dep(repo_root, "dmt-logging", "dmt_logging")
    adapter_type = _get(target, "type")
    module_name, pip_name = _DRIVERS[adapter_type] if adapter_type in _DRIVERS else (None, driver_for(adapter_type))
    creds = dict(_get(target, "credentials") or {})
    db = _get(target, "database")
    _check_keys(adapter_type, creds)
    try:
        mod = importlib.import_module(module_name)
    except ImportError:
        raise ConnectionFailed("install %s to use the %s adapter" % (pip_name, adapter_type))
    timeout = creds.get("connect_timeout")
    retries = _val(creds, "connect_retries", 1)
    attempt = 0
    while True:
        try:
            raw = _open_raw(adapter_type, mod, creds, db, timeout)
            break
        except Exception as exc:
            if attempt >= retries:
                redact = _get(logging_mod, "redact")
                raise ConnectionFailed(redact(str(exc)))
            time.sleep(2 ** attempt)
            attempt += 1
    if adapter_type in _ATTR_AUTOCOMMIT:
        raw.autocommit = True
    return Connection(adapter_type, raw, mod, logging_mod)


def _translate(sql, fmt):
    out = []
    quote = None
    index = 0
    for ch in sql:
        if quote is not None:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "?":
            out.append(fmt(index))
            index += 1
        else:
            out.append(ch)
    return "".join(out)


def _bq_type(value):
    if isinstance(value, bool):
        return "BOOL"
    if isinstance(value, int):
        return "INT64"
    if isinstance(value, float):
        return "FLOAT64"
    return "STRING"


class Connection:
    def __init__(self, adapter_type, raw, driver, logging_mod):
        self.adapter_type = adapter_type
        self._raw = raw
        self._driver = driver
        self._logging = logging_mod

    def _run(self, sql, params, want_rows):
        adapter = self.adapter_type
        log = _get(self._logging, "log")
        redact = _get(self._logging, "redact")
        before = time.monotonic()
        error = None
        result = None
        try:
            result = self._dispatch(sql, params, want_rows)
        except Exception as exc:
            error = exc
        after = time.monotonic()
        duration_ms = int((after - before) * 1000)
        log("debug", "sql.run", "ran sql", adapter=adapter, sql=sql, duration_ms=duration_ms)
        if error is not None:
            message = redact(str(error))
            log("warn", "sql.error", message, adapter=adapter, sql=sql, error=message)
            raise QueryError(sql, message)
        return result

    def _dispatch(self, sql, params, want_rows):
        adapter = self.adapter_type
        raw = self._raw
        text = sql if params is None else _translate(sql, _PLACEHOLDERS[adapter])
        if adapter == "bigquery":
            if params is None:
                job = raw.query(text)
            else:
                bq = self._driver
                qparams = [
                    bq.ScalarQueryParameter("p%d" % i, _bq_type(v), v)
                    for i, v in enumerate(params)
                ]
                job = raw.query(text, job_config=bq.QueryJobConfig(query_parameters=qparams))
            rows = job.result()
            if want_rows:
                return [{k.lower(): v for k, v in row.items()} for row in rows]
            return None
        if adapter == "duckdb":
            target = raw
        else:
            target = raw.cursor()
        if params is None:
            target.execute(text)
        elif adapter == "databricks":
            target.execute(text, {"p%d" % i: v for i, v in enumerate(params)})
        else:
            target.execute(text, list(params))
        if want_rows:
            cols = [d[0].lower() for d in (target.description or ())]
            return [dict(zip(cols, row)) for row in target.fetchall()]
        return None

    def execute(self, sql, params=None):
        self._run(sql, params, False)
        return None

    def query(self, sql, params=None):
        return self._run(sql, params, True)

    def begin(self):
        adapter = self.adapter_type
        if adapter == "duckdb":
            self._raw.begin()
        elif adapter == "snowflake":
            self._raw.autocommit(False)
        elif adapter in _ATTR_AUTOCOMMIT:
            self._raw.autocommit = False

    def _finish(self, method):
        adapter = self.adapter_type
        if adapter == "bigquery":
            return
        getattr(self._raw, method)()
        if adapter == "snowflake":
            self._raw.autocommit(True)
        elif adapter in _ATTR_AUTOCOMMIT:
            self._raw.autocommit = True

    def commit(self):
        self._finish("commit")

    def rollback(self):
        self._finish("rollback")

    def close(self):
        self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False
