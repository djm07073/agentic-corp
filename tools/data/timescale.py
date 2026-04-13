"""TimescaleDB access layer for the Quant team's PIT market-data store.

Design:
  - Every data connector owns its own table under the `market` schema.
    Example: market.binance_funding, market.yfinance_ohlcv, market.pykrx_eod.
  - Each table is a Timescale hypertable partitioned by `effective_ts`.
  - Every row carries (vintage_ts, effective_ts) so restatements APPEND rather
    than overwrite -- Researchers can reconstruct 'what we knew on date T'.
  - Connector modules call `ensure_table()` at import time (idempotent migration).
  - Connectors call `upsert_rows()` / `copy_rows()` to write, and
    `query_pit()` helpers to read.

Why per-connector tables (vs. one wide table with JSON):
  - Schema safety: pandera-validated DataFrame -> typed columns -> Postgres
    rejects bad writes at the boundary.
  - Query performance: column-projection + BRIN/hypertable chunk pruning works
    only with real typed columns.
  - Independent evolution: restating the funding schema never risks OHLCV rows.
  - Debuggability: a single bad connector's bug is confined to its own table.
"""

from __future__ import annotations

import logging
import os
from contextlib import contextmanager
from typing import Iterable, Sequence

import psycopg
from psycopg import sql
from psycopg_pool import ConnectionPool

logger = logging.getLogger("timescale")

_POOL: ConnectionPool | None = None

# all market-data tables live under this schema.
MARKET_SCHEMA = "market"


def _url() -> str:
    url = os.getenv("TIMESCALE_URL")
    if not url:
        raise RuntimeError(
            "TIMESCALE_URL is not set. In docker-compose this is injected for the "
            "quant-worker. For local scripts, export it manually, e.g. "
            "postgresql://quant:quantdev@localhost:5432/quant"
        )
    return url


def get_pool() -> ConnectionPool:
    """lazy-initialized process-wide connection pool."""
    global _POOL
    if _POOL is None:
        _POOL = ConnectionPool(
            conninfo=_url(),
            min_size=1,
            max_size=int(os.getenv("TIMESCALE_POOL_MAX", "8")),
            kwargs={"autocommit": False},
        )
    return _POOL


@contextmanager
def conn():
    """yield a pooled connection. commits on success, rolls back on exception."""
    with get_pool().connection() as c:
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise


def _bootstrap(c: psycopg.Connection) -> None:
    """one-time setup: create extension + schema. idempotent."""
    with c.cursor() as cur:
        cur.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
        cur.execute(sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(sql.Identifier(MARKET_SCHEMA)))


def ensure_table(
    name: str,
    ddl: str,
    time_column: str = "effective_ts",
    chunk_interval: str = "7 days",
    compress_after: str | None = "30 days",
    indexes: Sequence[str] = (),
) -> None:
    """create a hypertable idempotently. meant to be called at connector import time.

    args:
      name: unqualified table name; lives under `market.<name>`.
      ddl: CREATE TABLE body (column defs + PK). do NOT include schema or IF NOT EXISTS.
      time_column: partitioning column. must be TIMESTAMPTZ.
      chunk_interval: hypertable chunk interval (e.g. '7 days', '1 day', '1 hour').
      compress_after: enable compression on chunks older than this (None to skip).
      indexes: extra CREATE INDEX statements (without the table prefix).

    example:
      ensure_table(
          name="binance_funding",
          ddl='''(
              symbol       TEXT NOT NULL,
              effective_ts TIMESTAMPTZ NOT NULL,
              vintage_ts   TIMESTAMPTZ NOT NULL,
              funding_rate NUMERIC NOT NULL,
              source       TEXT NOT NULL DEFAULT 'binance',
              PRIMARY KEY (symbol, effective_ts, vintage_ts)
          )''',
          indexes=["CREATE INDEX IF NOT EXISTS ix_binance_funding_symbol_ts "
                  "ON market.binance_funding (symbol, effective_ts DESC)"],
      )
    """
    qualified = sql.Identifier(MARKET_SCHEMA, name)
    with conn() as c:
        _bootstrap(c)
        with c.cursor() as cur:
            cur.execute(
                sql.SQL("CREATE TABLE IF NOT EXISTS {} {}").format(
                    qualified, sql.SQL(ddl)
                )
            )
            cur.execute(
                "SELECT create_hypertable(%s, %s, chunk_time_interval => INTERVAL %s, "
                "if_not_exists => TRUE)",
                (f"{MARKET_SCHEMA}.{name}", time_column, chunk_interval),
            )
            if compress_after:
                cur.execute(
                    sql.SQL("ALTER TABLE {} SET (timescaledb.compress, "
                            "timescaledb.compress_segmentby = 'symbol')").format(qualified)
                )
                cur.execute(
                    "SELECT add_compression_policy(%s, INTERVAL %s, if_not_exists => TRUE)",
                    (f"{MARKET_SCHEMA}.{name}", compress_after),
                )
            for stmt in indexes:
                cur.execute(stmt)
    logger.info("ensured hypertable %s.%s", MARKET_SCHEMA, name)


def copy_rows(name: str, columns: Sequence[str], rows: Iterable[Sequence]) -> int:
    """bulk insert via COPY. fastest path for backfills.

    conflicts on the PK are NOT handled here -- use upsert_rows() if you need that.
    returns number of rows inserted.
    """
    qualified = sql.Identifier(MARKET_SCHEMA, name)
    col_sql = sql.SQL(", ").join(map(sql.Identifier, columns))
    count = 0
    with conn() as c:
        with c.cursor() as cur, cur.copy(
            sql.SQL("COPY {} ({}) FROM STDIN").format(qualified, col_sql)
        ) as cp:
            for row in rows:
                cp.write_row(row)
                count += 1
    return count


def upsert_rows(
    name: str,
    columns: Sequence[str],
    rows: Iterable[Sequence],
    conflict_cols: Sequence[str],
) -> int:
    """insert rows with ON CONFLICT DO NOTHING on the conflict columns.

    this is the default for incremental pulls where some rows may already exist.
    for restatement-aware writes, include vintage_ts in conflict_cols so each
    vintage becomes a new row.
    """
    qualified = sql.Identifier(MARKET_SCHEMA, name)
    col_sql = sql.SQL(", ").join(map(sql.Identifier, columns))
    placeholders = sql.SQL(", ").join(sql.Placeholder() * len(columns))
    conflict_sql = sql.SQL(", ").join(map(sql.Identifier, conflict_cols))
    stmt = sql.SQL(
        "INSERT INTO {} ({}) VALUES ({}) ON CONFLICT ({}) DO NOTHING"
    ).format(qualified, col_sql, placeholders, conflict_sql)

    count = 0
    with conn() as c, c.cursor() as cur:
        for row in rows:
            cur.execute(stmt, row)
            count += cur.rowcount
    return count


def query_pit(
    name: str,
    symbols: Sequence[str],
    start: str,
    end: str,
    as_of: str,
    symbol_col: str = "symbol",
    time_col: str = "effective_ts",
) -> list[dict]:
    """point-in-time query: for each (symbol, effective_ts), return the row
    whose vintage_ts is the most recent but <= as_of.

    this is the canonical read path for backtests. never bypass.
    """
    qualified = sql.Identifier(MARKET_SCHEMA, name)
    stmt = sql.SQL(
        """
        SELECT DISTINCT ON ({sym}, {ts}) *
        FROM {tbl}
        WHERE {sym} = ANY(%s)
          AND {ts} BETWEEN %s AND %s
          AND vintage_ts <= %s
        ORDER BY {sym}, {ts}, vintage_ts DESC
        """
    ).format(
        sym=sql.Identifier(symbol_col),
        ts=sql.Identifier(time_col),
        tbl=qualified,
    )
    with conn() as c, c.cursor(row_factory=psycopg.rows.dict_row) as cur:
        cur.execute(stmt, (list(symbols), start, end, as_of))
        return cur.fetchall()


def latest_vintage(name: str, symbol: str, symbol_col: str = "symbol") -> str | None:
    """return the most recent vintage_ts we have for a given symbol. used by
    incremental pulls to decide where to resume from.
    """
    qualified = sql.Identifier(MARKET_SCHEMA, name)
    stmt = sql.SQL("SELECT MAX(vintage_ts) FROM {} WHERE {} = %s").format(
        qualified, sql.Identifier(symbol_col)
    )
    with conn() as c, c.cursor() as cur:
        cur.execute(stmt, (symbol,))
        (ts,) = cur.fetchone()
        return ts.isoformat() if ts else None
