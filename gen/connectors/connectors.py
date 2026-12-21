"""Connectors: open a warehouse connection and wrap it in a uniform interface."""

import importlib
import importlib.util
import math
import os
import sys
import time


_DRIVERS = {
    "duckdb": ("duckdb", "duckdb"),
    "postgres": ("psycopg", "psycopg[binary]"),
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
_FLAG_AUTOCOMMIT = ("postgres", "redshift", "databricks", "sqlserver", "synapse", "fabric", "oracle")

# adapter -> (lock_timeout supported, statement_timeout supported)
_TIMEOUT_SUPPORT = {
    "postgres": (True, True),
    "redshift": (False, True),
    "snowflake": (True, True),
    "sqlserver": (True, True),
    "synapse": (False, True),
    "fabric": (False, True),
    "oracle": (True, True),
    "duckdb": (False, False),
    "bigquery": (False, False),
    "databricks": (False, False),
}


class ConnectionFailed(Exception):
    pass


class QueryError(Exception):
    def __init__(self, sql, message):
        super().__init__(message)
        self.sql = sql
        self.message = message


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent


def _load_dep(slug, name, repo_root):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root() or "", "gen", slug)
    flat = os.path.join(base, name + ".py")
    if os.path.isfile(flat):
        path = flat
        search = None
    else:
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def driver_for(adapter_type):
    if adapter_type not in _DRIVERS:
        raise ValueError(f"unknown adapter type: {adapter_type}")
    return _DRIVERS[adapter_type][1]


def _present(**kwargs):
    return {k: v for k, v in kwargs.items() if v is not None}


def _require(creds, adapter, *keys):
    for key in keys:
        if creds.get(key) is None:
            raise ConnectionFailed(f"missing required key '{key}' for the {adapter} adapter")


def _ms(x):
    return int(round(x * 1000))


def _placeholder(adapter, i):
    if adapter in ("duckdb",) + _PYODBC_TYPES:
        return "?"
    if adapter in ("postgres", "redshift", "snowflake"):
        return "%s"
    if adapter == "oracle":
        return f":{i + 1}"
    if adapter == "bigquery":
        return f"@p{i}"
    return f":p{i}"


def _translate(adapter, sql):
    out = []
    quote = None
    i = 0
    for ch in sql:
        if quote is not None:
            out.append(ch)
            if ch == quote:
                quote = None
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "?":
            out.append(_placeholder(adapter, i))
            i += 1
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
    def __init__(self, raw, adapter_type, driver, logging):
        self.raw = raw
        self.adapter_type = adapter_type
        self._driver = driver
        self._logging = logging

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def _run(self, sql, params, fetch):
        adapter = self.adapter_type
        text = sql if params is None else _translate(adapter, sql)
        before = time.monotonic()
        try:
            rows = None
            if adapter == "duckdb":
                if params is None:
                    self.raw.execute(text)
                else:
                    self.raw.execute(text, list(params))
                if fetch:
                    names = [d[0] for d in self.raw.description]
                    rows = [dict(zip((n.lower() for n in names), r)) for r in self.raw.fetchall()]
            elif adapter == "bigquery":
                if params is None:
                    job = self.raw.query(text)
                else:
                    qparams = [
                        self._driver.ScalarQueryParameter(f"p{i}", _bq_type(v), v)
                        for i, v in enumerate(params)
                    ]
                    config = self._driver.QueryJobConfig(query_parameters=qparams)
                    job = self.raw.query(text, job_config=config)
                result = job.result()
                if fetch:
                    rows = [{str(k).lower(): v for k, v in r.items()} for r in result]
            else:
                cur = self.raw.cursor()
                try:
                    if params is None:
                        cur.execute(text)
                    elif adapter == "databricks":
                        cur.execute(text, {f"p{i}": v for i, v in enumerate(params)})
                    else:
                        cur.execute(text, list(params))
                    if fetch:
                        names = [d[0] for d in cur.description]
                        rows = [dict(zip((n.lower() for n in names), r)) for r in cur.fetchall()]
                finally:
                    cur.close()
        except Exception as e:
            after = time.monotonic()
            duration = int((after - before) * 1000)
            message = self._logging.redact(str(e))
            self._logging.log("debug", "sql.run", sql, adapter=adapter, sql=sql, duration_ms=duration)
            self._logging.log("debug", "sql.error", message, adapter=adapter, sql=sql)
            raise QueryError(sql, message) from None
        after = time.monotonic()
        duration = int((after - before) * 1000)
        self._logging.log("debug", "sql.run", sql, adapter=adapter, sql=sql, duration_ms=duration)
        return rows

    def execute(self, sql, params=None):
        self._run(sql, params, False)
        return None

    def query(self, sql, params=None):
        return self._run(sql, params, True)

    def begin(self):
        if self.adapter_type == "duckdb":
            self.raw.begin()
        elif self.adapter_type == "snowflake":
            self.raw.autocommit(False)
        elif self.adapter_type in _FLAG_AUTOCOMMIT:
            self.raw.autocommit = False

    def commit(self):
        self._end("commit")

    def rollback(self):
        self._end("rollback")

    def _end(self, method):
        if self.adapter_type == "bigquery":
            return
        getattr(self.raw, method)()
        if self.adapter_type == "snowflake":
            self.raw.autocommit(True)
        elif self.adapter_type in _FLAG_AUTOCOMMIT:
            self.raw.autocommit = True

    def close(self):
        self.raw.close()


def _validate_timeouts(creds):
    for key in ("lock_timeout", "statement_timeout"):
        value = creds.get(key)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not value > 0:
            raise ConnectionFailed(f"{key} must be a positive number of seconds")


def _driver_call(adapter, mod, creds, db, T, lock, stmt):
    if adapter == "duckdb":
        raw = mod.connect(
            database=creds.get("path") or ":memory:",
            read_only=bool(creds.get("read_only")),
        )
        for ext in creds.get("extensions") or []:
            raw.execute(f"INSTALL {ext}")
            raw.execute(f"LOAD {ext}")
        return raw
    if adapter == "postgres":
        if creds.get("dsn") is not None:
            return mod.connect(creds["dsn"], application_name="dmt", connect_timeout=T, autocommit=True)
        return mod.connect(**_present(
            host=creds.get("host"), port=creds.get("port", 5432), user=creds.get("user"),
            password=creds.get("password"), dbname=db, sslmode=creds.get("sslmode"),
            application_name="dmt", connect_timeout=T, autocommit=True,
        ))
    if adapter == "redshift":
        if creds.get("iam"):
            return mod.connect(**_present(
                iam=True, cluster_identifier=creds.get("cluster_identifier"),
                db_user=creds.get("db_user"), region=creds.get("region"),
                profile=creds.get("profile"), database=db, timeout=T,
            ))
        return mod.connect(**_present(
            host=creds.get("host"), port=creds.get("port", 5439), user=creds.get("user"),
            password=creds.get("password"), database=db, timeout=T,
        ))
    if adapter == "snowflake":
        session = {"QUERY_TAG": "dmt"}
        if lock is not None:
            session["LOCK_TIMEOUT"] = math.ceil(lock)
        if stmt is not None:
            session["STATEMENT_TIMEOUT_IN_SECONDS"] = math.ceil(stmt)
        return mod.connect(**_present(
            account=creds.get("account"), user=creds.get("user"), password=creds.get("password"),
            private_key_file=creds.get("private_key_path"),
            private_key_file_pwd=creds.get("private_key_passphrase"),
            authenticator=creds.get("authenticator"), role=creds.get("role"),
            warehouse=creds.get("warehouse"), database=db, login_timeout=T,
            autocommit=True, session_parameters=session,
        ))
    if adapter == "bigquery":
        method = creds.get("method") or "oauth"
        project = creds.get("project")
        location = creds.get("location")
        if method == "service-account":
            return mod.Client.from_service_account_json(creds.get("keyfile"), project=project, location=location)
        if method == "service-account-json":
            return mod.Client.from_service_account_info(creds.get("keyfile_json"), project=project, location=location)
        return mod.Client(project=project, location=location)
    if adapter == "databricks":
        return mod.connect(**_present(
            server_hostname=creds.get("host"), http_path=creds.get("http_path"),
            access_token=creds.get("token"), client_id=creds.get("client_id"),
            client_secret=creds.get("client_secret"), catalog=db,
        ))
    if adapter in _PYODBC_TYPES:
        parts = [
            "DRIVER={" + (creds.get("driver") or "ODBC Driver 18 for SQL Server") + "}",
            f"SERVER={creds.get('server')},{creds.get('port', 1433)}",
            f"DATABASE={db}",
            "Encrypt=" + ("yes" if creds.get("encrypt", True) else "no"),
            "TrustServerCertificate=" + ("yes" if creds.get("trust_cert", False) else "no"),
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
        return mod.connect(";".join(parts), timeout=T)
    dsn = creds.get("dsn")
    if dsn is None:
        dsn = f"{creds.get('host')}:{creds.get('port', 1521)}/{creds.get('service_name')}"
    return mod.connect(user=creds.get("user"), password=creds.get("password"), dsn=dsn, tcp_connect_timeout=T)


def _check_required(adapter, creds):
    if adapter == "postgres":
        if creds.get("dsn") is None:
            _require(creds, adapter, "host")
    elif adapter == "redshift":
        if creds.get("iam"):
            _require(creds, adapter, "cluster_identifier", "db_user")
        else:
            _require(creds, adapter, "host", "user", "password")
    elif adapter == "snowflake":
        _require(creds, adapter, "account", "user")
    elif adapter == "bigquery":
        _require(creds, adapter, "project")
        method = creds.get("method") or "oauth"
        if method == "service-account":
            _require(creds, adapter, "keyfile")
        elif method == "service-account-json":
            _require(creds, adapter, "keyfile_json")
    elif adapter == "databricks":
        _require(creds, adapter, "host", "http_path")
    elif adapter in _PYODBC_TYPES:
        _require(creds, adapter, "server")
        auth = creds.get("authentication")
        if auth is None:
            _require(creds, adapter, "user", "password")
        elif auth == "ActiveDirectoryServicePrincipal":
            _require(creds, adapter, "client_id", "client_secret")
    elif adapter == "oracle":
        _require(creds, adapter, "user", "password")
        if creds.get("dsn") is None:
            _require(creds, adapter, "host", "service_name")


def connect(target, *, repo_root=None):
    logging = _load_dep("dmt-logging", "dmt_logging", repo_root)
    adapter = _get(target, "type")
    creds = dict(_get(target, "credentials") or {})
    db = _get(target, "database")
    module_name, pip_name = _DRIVERS[adapter]
    try:
        mod = importlib.import_module(module_name)
    except ImportError:
        raise ConnectionFailed(f"install {pip_name} to use the {adapter} adapter") from None
    _check_required(adapter, creds)
    _validate_timeouts(creds)

    T = creds.get("connect_timeout")
    retries = creds.get("connect_retries")
    if retries is None:
        retries = 1
    lock = creds.get("lock_timeout")
    stmt = creds.get("statement_timeout")

    attempt = 0
    while True:
        try:
            raw = _driver_call(adapter, mod, creds, db, T, lock, stmt)
            break
        except Exception as e:
            if attempt >= retries:
                raise ConnectionFailed(logging.redact(str(e))) from None
            time.sleep(2 ** attempt)
            attempt += 1

    if adapter in _FLAG_AUTOCOMMIT:
        raw.autocommit = True

    conn = Connection(raw, adapter, mod, logging)

    lock_ok, stmt_ok = _TIMEOUT_SUPPORT[adapter]
    if lock is not None:
        if not lock_ok:
            logging.log("warn", "connect.timeout_unsupported",
                        f"lock_timeout is not supported on {adapter}; ignored")
        elif adapter == "postgres":
            conn.execute(f"SET lock_timeout = {_ms(lock)}")
        elif adapter == "sqlserver":
            conn.execute(f"SET LOCK_TIMEOUT {_ms(lock)}")
        elif adapter == "oracle":
            conn.execute(f"ALTER SESSION SET DDL_LOCK_TIMEOUT = {math.ceil(lock)}")
    if stmt is not None:
        if not stmt_ok:
            logging.log("warn", "connect.timeout_unsupported",
                        f"statement_timeout is not supported on {adapter}; ignored")
        elif adapter == "postgres":
            conn.execute(f"SET statement_timeout = {_ms(stmt)}")
        elif adapter == "redshift":
            conn.execute(f"SET statement_timeout TO {_ms(stmt)}")
        elif adapter in _PYODBC_TYPES:
            raw.timeout = math.ceil(stmt)
        elif adapter == "oracle":
            raw.call_timeout = _ms(stmt)
    return conn
