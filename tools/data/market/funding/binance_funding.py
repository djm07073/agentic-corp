"""Binance USDT-M perps funding-rate connector.

REFERENCE IMPLEMENTATION -- every new data connector should follow this shape:

  1. TABLE_NAME      : unique snake_case identifier. becomes `market.<TABLE_NAME>`.
  2. SCHEMA_DDL      : CREATE TABLE body (columns + PK). effective_ts TIMESTAMPTZ required.
  3. migrate()       : call ensure_table(...) once; safe to call on every import.
  4. backfill(...)   : one-shot historical pull. idempotent via ON CONFLICT.
  5. incremental()   : resume from max(vintage_ts); append new rows only.
  6. load(...)       : public read API. delegates to timescale.query_pit().

Researchers and the backtest engineer ONLY call load(). They never touch the DB
directly -- all PIT semantics are enforced inside this module.
"""

from __future__ import annotations

import datetime as dt
import logging
import os
from typing import Sequence

import httpx
import pandas as pd

from tools.data.timescale import (
    ensure_table,
    latest_vintage,
    query_pit,
    upsert_rows,
)

logger = logging.getLogger("binance_funding")

TABLE_NAME = "binance_funding"

# effective_ts = the funding event's publication time (fundingTime from Binance).
# vintage_ts  = when WE fetched the row. restatements append a new vintage row.
# (symbol, effective_ts, vintage_ts) is the PK so restatements are preserved.
SCHEMA_DDL = """(
    symbol       TEXT NOT NULL,
    effective_ts TIMESTAMPTZ NOT NULL,
    vintage_ts   TIMESTAMPTZ NOT NULL,
    funding_rate DOUBLE PRECISION NOT NULL,
    mark_price   DOUBLE PRECISION,
    source       TEXT NOT NULL DEFAULT 'binance_usdm',
    PRIMARY KEY (symbol, effective_ts, vintage_ts)
)"""

INDEXES = (
    "CREATE INDEX IF NOT EXISTS ix_binance_funding_symbol_ts "
    "ON market.binance_funding (symbol, effective_ts DESC)",
)

_API = "https://fapi.binance.com/fapi/v1/fundingRate"


def migrate() -> None:
    """idempotent hypertable creation. call at import time or from a startup hook."""
    ensure_table(
        name=TABLE_NAME,
        ddl=SCHEMA_DDL,
        time_column="effective_ts",
        chunk_interval="7 days",
        compress_after="30 days",
        indexes=INDEXES,
    )


def _fetch_page(symbol: str, start_ms: int, end_ms: int, limit: int = 1000) -> list[dict]:
    with httpx.Client(timeout=30) as cli:
        r = cli.get(
            _API,
            params={"symbol": symbol, "startTime": start_ms, "endTime": end_ms, "limit": limit},
        )
        r.raise_for_status()
        return r.json()


def _rows_from_payload(symbol: str, payload: list[dict], now: dt.datetime) -> list[tuple]:
    rows: list[tuple] = []
    for item in payload:
        effective_ts = dt.datetime.fromtimestamp(item["fundingTime"] / 1000, tz=dt.timezone.utc)
        rows.append((
            symbol,
            effective_ts,
            now,                                 # vintage_ts
            float(item["fundingRate"]),
            float(item.get("markPrice")) if item.get("markPrice") else None,
            "binance_usdm",
        ))
    return rows


def backfill(symbols: Sequence[str], start: str, end: str) -> int:
    """one-shot historical pull. (symbol, effective_ts, vintage_ts) conflicts -> skip.
    safe to re-run: same inputs -> same rows; restated rows get a new vintage_ts.
    """
    migrate()
    now = dt.datetime.now(tz=dt.timezone.utc)
    start_ms = int(pd.Timestamp(start, tz="UTC").timestamp() * 1000)
    end_ms = int(pd.Timestamp(end, tz="UTC").timestamp() * 1000)

    total = 0
    for symbol in symbols:
        cursor = start_ms
        while cursor < end_ms:
            payload = _fetch_page(symbol, cursor, end_ms)
            if not payload:
                break
            rows = _rows_from_payload(symbol, payload, now)
            inserted = upsert_rows(
                TABLE_NAME,
                columns=("symbol", "effective_ts", "vintage_ts", "funding_rate", "mark_price", "source"),
                rows=rows,
                conflict_cols=("symbol", "effective_ts", "vintage_ts"),
            )
            total += inserted
            # advance cursor past the last fundingTime
            cursor = int(payload[-1]["fundingTime"]) + 1
            if len(payload) < 1000:
                break
    logger.info("binance_funding backfill: %d rows inserted", total)
    return total


def incremental(symbols: Sequence[str]) -> int:
    """resume from latest vintage per symbol. intended for scheduled runs."""
    migrate()
    now = dt.datetime.now(tz=dt.timezone.utc)
    end_ms = int(now.timestamp() * 1000)

    total = 0
    for symbol in symbols:
        last = latest_vintage(TABLE_NAME, symbol)
        start = pd.Timestamp(last).tz_convert("UTC") if last else pd.Timestamp("2020-01-01", tz="UTC")
        start_ms = int(start.timestamp() * 1000)
        if start_ms >= end_ms:
            continue
        payload = _fetch_page(symbol, start_ms, end_ms)
        if not payload:
            continue
        rows = _rows_from_payload(symbol, payload, now)
        total += upsert_rows(
            TABLE_NAME,
            columns=("symbol", "effective_ts", "vintage_ts", "funding_rate", "mark_price", "source"),
            rows=rows,
            conflict_cols=("symbol", "effective_ts", "vintage_ts"),
        )
    logger.info("binance_funding incremental: %d rows inserted", total)
    return total


def load(symbols: Sequence[str], start: str, end: str, as_of: str | None = None) -> pd.DataFrame:
    """PIT-correct read. `as_of` defaults to now -- override to reproduce a past decision."""
    as_of = as_of or dt.datetime.now(tz=dt.timezone.utc).isoformat()
    rows = query_pit(TABLE_NAME, symbols, start, end, as_of)
    return pd.DataFrame(rows)


if __name__ == "__main__":
    # manual dev usage:
    #   TIMESCALE_URL=postgresql://quant:quantdev@localhost:5432/quant \
    #     python -m tools.data.market.funding.binance_funding
    logging.basicConfig(level=logging.INFO)
    migrate()
    print("migrated:", TABLE_NAME)
