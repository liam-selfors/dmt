"""Connectors: open a warehouse connection per adapter type behind one uniform interface."""

import importlib
import importlib.util
import math
import os
import sys
import time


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

_PYODBC_TYPES = ("sqlserver", "synapse", "fabric")
_AUTOCOMMIT_ATTR_TYPES = ("postgres", "redshift", "databricks", "oracle") + _PYODBC_TYPES


class ConnectionFailed(Exception):
    pass


class QueryError(Exception):
    def __init__(self, sql, message):
        super().__init__(message)
        self.sql = sql
        self.message = message

    def __str__(self):
        return self.message


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent


def _load_dep(repo_root, slug, name):
    base = None
    if repo_root is not None:
        cand = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(cand):
            base = cand
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    locations = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        locations = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(
        name, path, submodule_search_locations=locations
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def driver_for(adapter_type):
    if adapter_type not in _DRIVERS:
        raise ValueError(f"unknown adapter type {adapter_type!r}")
    return _DRIVERS[adapter_type][1]


def _translate(sql, style):
    out = []
    quote = None
    n = 0
    for ch in sql:
        if quote is not None:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "?":
            out.append(style(n))
            n += 1
        else:
            out.append(ch)
    return "".join(out)


_STYLES = {
    "duckdb": lambda n: "?",
    "sqlserver": lambda n: "?",
    "synapse": lambda n: "?",
    "fabric": lambda n: "?",
    "postgres": lambda n: "%s",
    "redshift": lambda n: "%s",
    "snowflake": lambda n: "%s",
    "oracle": lambda n: f":{n + 1}",
    "bigquery": lambda n: f"@p{n}",
    "databricks": lambda n: f":p{n}",
}


def _bq_type(value):
    if isinstance(value, bool):
        return "BOOL"
    if isinstance(value, int):
        return "INT64"
    if isinstance(value, float):
        return "FLOAT64"
    return "STRING"


class Connection:
    def __init__(self, raw, adapter_type, driver, logging_mod):
        self.raw = raw
        self.adapter_type = adapter_type
        self._driver = driver
        self._log = logging_mod

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def _run(self, sql, params, fetch):
        t = self.adapter_type
        if params is not None:
            sent = _translate(sql, _STYLES[t])
        else:
            sent = sql
        before = time.monotonic()
        error = None
        rows = None
        try:
            rows = self._dispatch(sent, params, fetch)
        except Exception as e:  # driver error
            error = e
        after = time.monotonic()
        duration_ms = int((after - before) * 1000)
        self._log.log("debug", "sql.run", sql, adapter=t, sql=sql, duration_ms=duration_ms)
        if error is not None:
            message = self._log.redact(str(error))
            self._log.log("debug", "sql.error", message, adapter=t, sql=sql)
            raise QueryError(sql, message) from None
        return rows

    def _dispatch(self, sql, params, fetch):
        t = self.adapter_type
        raw = self.raw
        if t == "duckdb":
            if params is None:
                raw.execute(sql)
            else:
                raw.execute(sql, list(params))
            if not fetch:
                return None
            cols = [d[0].lower() for d in raw.description]
            return [dict(zip(cols, row)) for row in raw.fetchall()]
        if t == "bigquery":
            if params is None:
                job = raw.query(sql)
            else:
                bq = self._driver
                config = bq.QueryJobConfig(
                    query_parameters=[
                        bq.ScalarQueryParameter(f"p{i}", _bq_type(v), v)
                        for i, v in enumerate(params)
                    ]
                )
                job = raw.query(sql, job_config=config)
            result = job.result()
            if not fetch:
                return None
            return [{k.lower(): v for k, v in row.items()} for row in result]
        cur = raw.cursor()
        try:
            if params is None:
                cur.execute(sql)
            elif t == "databricks":
                cur.execute(sql, {f"p{i}": v for i, v in enumerate(params)})
            else:
                cur.execute(sql, list(params))
            if not fetch:
                return None
            cols = [d[0].lower() for d in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]
        finally:
            cur.close()

    def execute(self, sql, params=None):
        self._run(sql, params, False)
        return None

    def query(self, sql, params=None):
        return self._run(sql, params, True)

    def begin(self):
        t = self.adapter_type
        if t == "duckdb":
            self.raw.begin()
        elif t == "snowflake":
            self.raw.autocommit(False)
        elif t in _AUTOCOMMIT_ATTR_TYPES:
            self.raw.autocommit = False

    def _finish(self, name):
        t = self.adapter_type
        if t == "bigquery":
            return
        getattr(self.raw, name)()
        if t == "snowflake":
            self.raw.autocommit(True)
        elif t in _AUTOCOMMIT_ATTR_TYPES:
            self.raw.autocommit = True

    def commit(self):
        self._finish("commit")

    def rollback(self):
        self._finish("rollback")

    def close(self):
        self.raw.close()


def _present(**kwargs):
    return {k: v for k, v in kwargs.items() if v is not None}


def _require(creds, adapter_type, *keys):
    for key in keys:
        if creds.get(key) is None:
            raise ConnectionFailed(f"{adapter_type} target is missing required key '{key}'")


def _check_required(t, creds):
    if t == "postgres":
        if creds.get("dsn") is None:
            _require(creds, t, "host")
    elif t == "redshift":
        if creds.get("iam"):
            _require(creds, t, "cluster_identifier", "db_user")
        else:
            _require(creds, t, "host")
    elif t == "snowflake":
        _require(creds, t, "account", "user")
    elif t == "bigquery":
        method = creds.get("method", "oauth")
        if method == "service-account":
            _require(creds, t, "keyfile")
        elif method == "service-account-json":
            _require(creds, t, "keyfile_json")
    elif t == "databricks":
        _require(creds, t, "host", "http_path")
    elif t in _PYODBC_TYPES:
        _require(creds, t, "server")
    elif t == "oracle":
        _require(creds, t, "user", "password")
        if creds.get("dsn") is None:
            _require(creds, t, "host", "service_name")


def _yes_no(value):
    return "yes" if value else "no"


def _opener(t, mod, creds, db, T, lock, stmt):
    if t == "duckdb":
        return lambda: mod.connect(
            database=creds.get("path") or ":memory:",
            read_only=bool(creds.get("read_only")),
        )
    if t == "postgres":
        if creds.get("dsn") is not None:
            return lambda: mod.connect(
                creds["dsn"], application_name="dmt", connect_timeout=T, autocommit=True
            )
        kwargs = _present(
            host=creds.get("host"),
            port=creds.get("port", 5432),
            user=creds.get("user"),
            password=creds.get("password"),
            dbname=db,
            sslmode=creds.get("sslmode"),
            application_name="dmt",
            connect_timeout=T,
            autocommit=True,
        )
        return lambda: mod.connect(**kwargs)
    if t == "redshift":
        if creds.get("iam"):
            kwargs = _present(
                iam=True,
                cluster_identifier=creds.get("cluster_identifier"),
                db_user=creds.get("db_user"),
                region=creds.get("region"),
                profile=creds.get("profile"),
                database=db,
                timeout=T,
            )
        else:
            kwargs = _present(
                host=creds.get("host"),
                port=creds.get("port", 5439),
                user=creds.get("user"),
                password=creds.get("password"),
                database=db,
                timeout=T,
            )
        return lambda: mod.connect(**kwargs)
    if t == "snowflake":
        session = {"QUERY_TAG": "dmt"}
        if lock is not None:
            session["LOCK_TIMEOUT"] = math.ceil(lock)
        if stmt is not None:
            session["STATEMENT_TIMEOUT_IN_SECONDS"] = math.ceil(stmt)
        kwargs = _present(
            account=creds.get("account"),
            user=creds.get("user"),
            password=creds.get("password"),
            private_key_file=creds.get("private_key_path"),
            private_key_file_pwd=creds.get("private_key_passphrase"),
            authenticator=creds.get("authenticator"),
            role=creds.get("role"),
            warehouse=creds.get("warehouse"),
            database=db,
            login_timeout=T,
            autocommit=True,
            session_parameters=session,
        )
        return lambda: mod.connect(**kwargs)
    if t == "bigquery":
        method = creds.get("method", "oauth")
        project = creds.get("project")
        location = creds.get("location")
        if method == "service-account":
            return lambda: mod.Client.from_service_account_json(
                creds["keyfile"], project=project, location=location
            )
        if method == "service-account-json":
            return lambda: mod.Client.from_service_account_info(
                creds["keyfile_json"], project=project, location=location
            )
        return lambda: mod.Client(project=project, location=location)
    if t == "databricks":
        kwargs = _present(
            server_hostname=creds.get("host"),
            http_path=creds.get("http_path"),
            access_token=creds.get("token"),
            client_id=creds.get("client_id"),
            client_secret=creds.get("client_secret"),
            catalog=db,
        )
        return lambda: mod.connect(**kwargs)
    if t in _PYODBC_TYPES:
        parts = [
            "DRIVER={" + creds.get("driver", "ODBC Driver 18 for SQL Server") + "}",
            f"SERVER={creds.get('server')},{creds.get('port', 1433)}",
            f"DATABASE={db}",
            f"Encrypt={_yes_no(creds.get('encrypt', True))}",
            f"TrustServerCertificate={_yes_no(creds.get('trust_cert', False))}",
        ]
        auth = creds.get("authentication")
        if auth is None:
            parts.append(f"UID={creds.get('user')}")
            parts.append(f"PWD={creds.get('password')}")
        else:
            parts.append(f"Authentication={auth}")
            if auth == "ActiveDirectoryServicePrincipal":
                parts.append(f"UID={creds.get('client_id')}")
                parts.append(f"PWD={creds.get('client_secret')}")
        conn = ";".join(parts)
        return lambda: mod.connect(conn, timeout=T)
    # oracle
    dsn = creds.get("dsn")
    if dsn is None:
        dsn = f"{creds.get('host')}:{creds.get('port', 1521)}/{creds.get('service_name')}"
    return lambda: mod.connect(
        user=creds.get("user"),
        password=creds.get("password"),
        dsn=dsn,
        tcp_connect_timeout=T,
    )


def _ms(x):
    return int(round(x * 1000))


def _unsupported(log, key, t):
    log.log(
        "warn",
        "connect.timeout_unsupported",
        f"{key} is not supported on {t}; ignored",
        adapter=t,
        key=key,
    )


def _apply_timeouts(conn, log, t, lock, stmt):
    if lock is not None:
        if t == "postgres":
            conn.execute(f"SET lock_timeout = {_ms(lock)}")
        elif t == "sqlserver":
            conn.execute(f"SET LOCK_TIMEOUT {_ms(lock)}")
        elif t == "oracle":
            conn.execute(f"ALTER SESSION SET DDL_LOCK_TIMEOUT = {math.ceil(lock)}")
        elif t != "snowflake":
            _unsupported(log, "lock_timeout", t)
    if stmt is not None:
        if t == "postgres":
            conn.execute(f"SET statement_timeout = {_ms(stmt)}")
        elif t == "redshift":
            conn.execute(f"SET statement_timeout TO {_ms(stmt)}")
        elif t in _PYODBC_TYPES:
            conn.raw.timeout = math.ceil(stmt)
        elif t == "oracle":
            conn.raw.call_timeout = _ms(stmt)
        elif t != "snowflake":
            _unsupported(log, "statement_timeout", t)


def connect(target, *, repo_root=None):
    log = _load_dep(repo_root, "dmt-logging", "dmt_logging")
    t = _get(target, "type")
    creds = _get(target, "credentials") or {}
    db = _get(target, "database")

    for key in ("lock_timeout", "statement_timeout"):
        value = creds.get(key)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0
        ):
            raise ConnectionFailed(f"{key} must be a positive number of seconds")
    lock = creds.get("lock_timeout")
    stmt = creds.get("statement_timeout")

    package = driver_for(t)
    _check_required(t, creds)

    module_name = _DRIVERS[t][0]
    try:
        mod = importlib.import_module(module_name)
    except ImportError:
        raise ConnectionFailed(f"install {package} to use the {t} adapter") from None

    opener = _opener(t, mod, creds, db, creds.get("connect_timeout"), lock, stmt)
    retries = creds.get("connect_retries", 1)
    attempt = 0
    while True:
        try:
            raw = opener()
            break
        except Exception as e:  # driver error
            if attempt >= retries:
                raise ConnectionFailed(log.redact(str(e))) from None
            time.sleep(2 ** attempt)
            attempt += 1

    conn = Connection(raw, t, mod, log)
    if t == "duckdb":
        for ext in creds.get("extensions") or []:
            raw.execute(f"INSTALL {ext}")
            raw.execute(f"LOAD {ext}")
    elif t == "snowflake":
        raw.autocommit(True)
    elif t in _AUTOCOMMIT_ATTR_TYPES:
        raw.autocommit = True

    _apply_timeouts(conn, log, t, lock, stmt)
    return conn
