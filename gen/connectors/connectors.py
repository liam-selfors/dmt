"""Connectors: open a warehouse connection per adapter type behind one uniform interface."""

import importlib
import importlib.util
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

_STYLES = {
    "duckdb": "qmark",
    "sqlserver": "qmark",
    "synapse": "qmark",
    "fabric": "qmark",
    "postgres": "format",
    "redshift": "format",
    "snowflake": "format",
    "oracle": "numeric",
    "bigquery": "bigquery",
    "databricks": "databricks",
}

_ATTR_AUTOCOMMIT = ("postgres", "redshift", "databricks", "sqlserver", "synapse", "fabric", "oracle")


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
    d = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(d) == "gen":
            return os.path.dirname(d)
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _load_dep(repo_root, slug, name):
    base = None
    if repo_root is not None:
        candidate = os.path.join(repo_root, "gen", slug)
        if os.path.isdir(candidate):
            base = candidate
    if base is None:
        base = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(base, name + ".py")
    search = None
    if not os.path.isfile(path):
        path = os.path.join(base, name, "__init__.py")
        search = [os.path.dirname(path)]
    path = os.path.realpath(path)
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=search)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def driver_for(adapter_type):
    if adapter_type not in _DRIVERS:
        raise ValueError("unknown adapter type: %s" % adapter_type)
    return _DRIVERS[adapter_type][1]


def _present(**kwargs):
    return {k: v for k, v in kwargs.items() if v is not None}


def _require(adapter_type, creds, *keys):
    for key in keys:
        if creds.get(key) is None:
            raise ConnectionFailed(
                "%s target is missing required connection key '%s'" % (adapter_type, key)
            )


def _yes_no(value):
    return "yes" if value else "no"


def _build_opener(adapter_type, driver, creds, db):
    """Return a zero-argument callable that opens and prepares the raw connection."""
    t = creds.get("connect_timeout")

    if adapter_type == "duckdb":
        def open_duckdb():
            raw = driver.connect(
                database=creds.get("path") or ":memory:",
                read_only=bool(creds.get("read_only")),
            )
            for ext in creds.get("extensions") or []:
                raw.execute("INSTALL %s" % ext)
                raw.execute("LOAD %s" % ext)
            return raw
        return open_duckdb

    if adapter_type == "postgres":
        if creds.get("dsn") is not None:
            args = (creds["dsn"],)
            kwargs = {"application_name": "dmt", "connect_timeout": t, "autocommit": True}
        else:
            _require(adapter_type, creds, "host")
            args = ()
            kwargs = _present(
                host=creds.get("host"),
                port=creds.get("port") or 5432,
                user=creds.get("user"),
                password=creds.get("password"),
                dbname=db,
                sslmode=creds.get("sslmode"),
                application_name="dmt",
                connect_timeout=t,
                autocommit=True,
            )
    elif adapter_type == "redshift":
        args = ()
        if creds.get("iam"):
            _require(adapter_type, creds, "cluster_identifier")
            kwargs = _present(
                iam=True,
                cluster_identifier=creds.get("cluster_identifier"),
                db_user=creds.get("db_user"),
                region=creds.get("region"),
                profile=creds.get("profile"),
                database=db,
                timeout=t,
            )
        else:
            _require(adapter_type, creds, "host")
            kwargs = _present(
                host=creds.get("host"),
                port=creds.get("port") or 5439,
                user=creds.get("user"),
                password=creds.get("password"),
                database=db,
                timeout=t,
            )
    elif adapter_type == "snowflake":
        _require(adapter_type, creds, "account", "user")
        args = ()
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
            login_timeout=t,
            autocommit=True,
            session_parameters={"QUERY_TAG": "dmt"},
        )

        def open_snowflake():
            raw = driver.connect(**kwargs)
            raw.autocommit(True)
            return raw
        return open_snowflake
    elif adapter_type == "bigquery":
        _require(adapter_type, creds, "project")
        project = creds.get("project")
        location = creds.get("location")
        method = creds.get("method") or "oauth"
        if method == "service-account":
            _require(adapter_type, creds, "keyfile")
            return lambda: driver.Client.from_service_account_json(
                creds["keyfile"], project=project, location=location
            )
        if method == "service-account-json":
            _require(adapter_type, creds, "keyfile_json")
            return lambda: driver.Client.from_service_account_info(
                creds["keyfile_json"], project=project, location=location
            )
        return lambda: driver.Client(project=project, location=location)
    elif adapter_type == "databricks":
        _require(adapter_type, creds, "host", "http_path")
        args = ()
        kwargs = _present(
            server_hostname=creds.get("host"),
            http_path=creds.get("http_path"),
            access_token=creds.get("token"),
            client_id=creds.get("client_id"),
            client_secret=creds.get("client_secret"),
            catalog=db,
        )
    elif adapter_type in ("sqlserver", "synapse", "fabric"):
        _require(adapter_type, creds, "server")
        driver_name = creds.get("driver") or "ODBC Driver 18 for SQL Server"
        port = creds.get("port") or 1433
        encrypt = creds.get("encrypt")
        if encrypt is None:
            encrypt = True
        parts = [
            "DRIVER={%s}" % driver_name,
            "SERVER=%s,%s" % (creds.get("server"), port),
            "DATABASE=%s" % db,
            "Encrypt=%s" % _yes_no(encrypt),
            "TrustServerCertificate=%s" % _yes_no(creds.get("trust_cert")),
        ]
        authentication = creds.get("authentication")
        if authentication is None:
            parts.append("UID=%s" % creds.get("user"))
            parts.append("PWD=%s" % creds.get("password"))
        else:
            parts.append("Authentication=%s" % authentication)
            if authentication == "ActiveDirectoryServicePrincipal":
                parts.append("UID=%s" % creds.get("client_id"))
                parts.append("PWD=%s" % creds.get("client_secret"))
        args = (";".join(parts),)
        kwargs = {"timeout": t}
    else:  # oracle
        _require(adapter_type, creds, "user", "password")
        dsn = creds.get("dsn")
        if dsn is None:
            _require(adapter_type, creds, "host", "service_name")
            dsn = "%s:%s/%s" % (creds.get("host"), creds.get("port") or 1521, creds.get("service_name"))
        args = ()
        kwargs = {
            "user": creds.get("user"),
            "password": creds.get("password"),
            "dsn": dsn,
            "tcp_connect_timeout": t,
        }

    def open_attr_autocommit():
        raw = driver.connect(*args, **kwargs)
        raw.autocommit = True
        return raw
    return open_attr_autocommit


def connect(target, *, repo_root=None):
    logging_mod = _load_dep(repo_root, "dmt-logging", "dmt_logging")
    adapter_type = _get(target, "type")
    creds = dict(_get(target, "credentials") or {})
    db = _get(target, "database")
    module_name, pip_package = _DRIVERS[adapter_type][0], driver_for(adapter_type)
    try:
        driver = importlib.import_module(module_name)
    except ImportError:
        raise ConnectionFailed("install %s to use the %s adapter" % (pip_package, adapter_type))
    opener = _build_opener(adapter_type, driver, creds, db)
    retries = creds.get("connect_retries")
    if retries is None:
        retries = 1
    attempt = 0
    while True:
        try:
            raw = opener()
            break
        except Exception as exc:
            if attempt >= retries:
                raise ConnectionFailed(logging_mod.redact(str(exc)))
            time.sleep(2 ** attempt)
            attempt += 1
    return Connection(raw, adapter_type, driver, logging_mod)


def _translate(sql, adapter_type):
    style = _STYLES[adapter_type]
    out = []
    quote = None
    index = 0
    for ch in sql:
        if quote is not None:
            if ch == quote:
                quote = None
            out.append(ch)
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif ch == "?":
            if style == "qmark":
                out.append("?")
            elif style == "format":
                out.append("%s")
            elif style == "numeric":
                out.append(":%d" % (index + 1))
            elif style == "bigquery":
                out.append("@p%d" % index)
            else:
                out.append(":p%d" % index)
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
        log = self._log
        before = time.monotonic()
        try:
            rows = self._dispatch(sql, params, fetch)
        except Exception as exc:
            after = time.monotonic()
            message = log.redact(str(exc))
            log.log("debug", "sql.run", "ran sql", adapter=self.adapter_type, sql=sql,
                    duration_ms=int((after - before) * 1000))
            log.log("warn", "sql.error", message, adapter=self.adapter_type, sql=sql)
            raise QueryError(sql, message)
        after = time.monotonic()
        log.log("debug", "sql.run", "ran sql", adapter=self.adapter_type, sql=sql,
                duration_ms=int((after - before) * 1000))
        return rows

    def _dispatch(self, sql, params, fetch):
        adapter = self.adapter_type
        if params is not None:
            sql = _translate(sql, adapter)
            params = list(params)
            if adapter == "databricks":
                params = {"p%d" % i: v for i, v in enumerate(params)}

        if adapter == "bigquery":
            if params is None:
                job = self.raw.query(sql)
            else:
                bq = self._driver
                config = bq.QueryJobConfig(query_parameters=[
                    bq.ScalarQueryParameter("p%d" % i, _bq_type(v), v) for i, v in enumerate(params)
                ])
                job = self.raw.query(sql, job_config=config)
            result = job.result()
            if not fetch:
                return None
            return [{k.lower(): v for k, v in dict(row).items()} for row in result]

        handle = self.raw if adapter == "duckdb" else self.raw.cursor()
        if params is None:
            handle.execute(sql)
        else:
            handle.execute(sql, params)
        if not fetch:
            return None
        columns = [d[0].lower() for d in handle.description]
        return [dict(zip(columns, row)) for row in handle.fetchall()]

    def execute(self, sql, params=None):
        self._run(sql, params, False)
        return None

    def query(self, sql, params=None):
        return self._run(sql, params, True)

    def begin(self):
        if self.adapter_type == "bigquery":
            return
        if self.adapter_type == "duckdb":
            self.raw.begin()
        elif self.adapter_type == "snowflake":
            self.raw.autocommit(False)
        else:
            self.raw.autocommit = False

    def _end(self, method):
        if self.adapter_type == "bigquery":
            return
        getattr(self.raw, method)()
        if self.adapter_type == "snowflake":
            self.raw.autocommit(True)
        elif self.adapter_type in _ATTR_AUTOCOMMIT:
            self.raw.autocommit = True

    def commit(self):
        self._end("commit")

    def rollback(self):
        self._end("rollback")

    def close(self):
        self.raw.close()
