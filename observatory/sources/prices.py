"""Open market prices (research source F34) for descriptive risk metrics.

Pluggable daily-close providers: **Stooq** (open CSV, no key) and a
**user-supplied CSV** (local, no rights issue). Bars are stored locally with a
content hash. This module fetches and stores prices only; it never places orders,
never redistributes prices, and returns no recommendation.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone

from ..storage import connect

PROVIDERS = {"yahoo", "stooq", "local"}
DEFAULT_PROVIDER = "yahoo"
STOOQ_URL = "https://stooq.com/q/d/l/"
YAHOO_URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
USER_AGENT = "Mozilla/5.0 capital-observatory-prices/0.1 (manual research)"
REQUEST_TIMEOUT_SECONDS = 20
MAX_RESPONSE_BYTES = 20_000_000
MAX_BARS = 20000


class PriceError(ValueError):
    """Raised when a price request or response is malformed."""


def _to_float(value):
    if value in (None, "", "N/A", "-"):
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _http_bytes(url: str, accept: str = "text/csv", *, retries: int = 2,
                backoff: float = 2.0, sleep=time.sleep) -> bytes:
    request = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": USER_AGENT})
    attempt = 0
    while True:
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:  # noqa: S310
                raw = response.read(MAX_RESPONSE_BYTES + 1)
            break
        except urllib.error.HTTPError as exc:
            if exc.code in {429, 500, 502, 503, 504} and attempt < retries:
                sleep(backoff * (2 ** attempt))
                attempt += 1
                continue
            raise PriceError(f"price provider returned HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError):
            if attempt < retries:
                sleep(backoff * (2 ** attempt))
                attempt += 1
                continue
            raise PriceError("price provider is unreachable") from None
    if len(raw) > MAX_RESPONSE_BYTES:
        raise PriceError("price response exceeded the size limit")
    return raw


def stooq_url(symbol: str) -> str:
    return f"{STOOQ_URL}?s={urllib.parse.quote(str(symbol))}&i=d"


def parse_daily_csv(content: bytes) -> list[dict]:
    """Parse a Date,Open,High,Low,Close[,Volume] CSV into bar dicts (newest last)."""
    if isinstance(content, str):
        text = content
    else:
        text = content.decode("utf-8", "replace")
    text = text.strip()
    if not text or text.lower().startswith("no data"):
        raise PriceError("price provider returned no data")
    reader = csv.reader(io.StringIO(text))
    rows = list(reader)
    if not rows:
        raise PriceError("price CSV is empty")
    header = [cell.strip().lower() for cell in rows[0]]
    if "date" not in header or "close" not in header:
        raise PriceError("price CSV must have Date and Close columns")
    index = {name: header.index(name) for name in ("date", "close", "open", "high", "low", "volume") if name in header}
    bars = []
    for row in rows[1:]:
        if len(row) <= index["close"]:
            continue
        try:
            bar_date = date.fromisoformat(row[index["date"]].strip())
        except ValueError:
            continue
        close = _to_float(row[index["close"]])
        if close is None:
            continue
        bars.append({
            "bar_date": bar_date.isoformat(),
            "close": close,
            "open": _to_float(row[index["open"]]) if "open" in index and len(row) > index["open"] else None,
            "high": _to_float(row[index["high"]]) if "high" in index and len(row) > index["high"] else None,
            "low": _to_float(row[index["low"]]) if "low" in index and len(row) > index["low"] else None,
            "volume": _to_float(row[index["volume"]]) if "volume" in index and len(row) > index["volume"] else None,
        })
        if len(bars) > MAX_BARS:
            raise PriceError("price series exceeded the configured bound")
    bars.sort(key=lambda item: item["bar_date"])
    if not bars:
        raise PriceError("price CSV had no valid rows")
    return bars


def yahoo_url(symbol: str, range_: str = "5y", interval: str = "1d") -> str:
    return f"{YAHOO_URL}{urllib.parse.quote(str(symbol))}?range={range_}&interval={interval}"


def parse_yahoo_json(content) -> list[dict]:
    """Parse a Yahoo Finance chart JSON into bar dicts (newest last)."""
    try:
        data = json.loads(content if isinstance(content, str) else content.decode("utf-8", "replace"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PriceError("price provider returned invalid JSON") from None
    results = (((data or {}).get("chart") or {}).get("result")) or []
    if not results:
        raise PriceError("price provider returned no data")
    result = results[0]
    stamps = result.get("timestamp") or []
    quote = (((result.get("indicators") or {}).get("quote")) or [{}])[0]
    closes = quote.get("close") or []
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    volumes = quote.get("volume") or []
    bars = []
    for index, stamp in enumerate(stamps):
        close = closes[index] if index < len(closes) else None
        if close is None:
            continue
        bar_date = datetime.fromtimestamp(stamp, tz=timezone.utc).date().isoformat()
        bars.append({
            "bar_date": bar_date,
            "close": _to_float(close),
            "open": _to_float(opens[index]) if index < len(opens) else None,
            "high": _to_float(highs[index]) if index < len(highs) else None,
            "low": _to_float(lows[index]) if index < len(lows) else None,
            "volume": _to_float(volumes[index]) if index < len(volumes) else None,
        })
        if len(bars) > MAX_BARS:
            raise PriceError("price series exceeded the configured bound")
    bars = [bar for bar in bars if bar["close"] is not None]
    bars.sort(key=lambda item: item["bar_date"])
    if not bars:
        raise PriceError("price JSON had no valid rows")
    return bars


def fetch_prices(symbol: str, *, source: str = DEFAULT_PROVIDER, fetch_bytes=None) -> list[dict]:
    if source not in PROVIDERS:
        raise PriceError(f"source must be one of {sorted(PROVIDERS)}")
    if not symbol or not str(symbol).strip():
        raise PriceError("symbol is required")
    symbol_text = str(symbol).strip()
    reader = fetch_bytes
    if source == "yahoo":
        content = (reader or _http_bytes)(yahoo_url(symbol_text), "application/json")
        return parse_yahoo_json(content)
    if source == "stooq":
        content = (reader or _http_bytes)(stooq_url(symbol_text))
        return parse_daily_csv(content)
    raise PriceError("only the yahoo and stooq providers fetch; use import for local files")


def _check_symbol(symbol: str) -> str:
    if not symbol or not str(symbol).strip():
        raise PriceError("symbol is required")
    return str(symbol).strip()


def import_prices(symbol: str, bars: list[dict], *, source: str = DEFAULT_PROVIDER,
                  instrument: str | None = None, execute: bool = False) -> dict:
    """Preview (default) or store daily bars for a symbol."""
    symbol = _check_symbol(symbol)
    if source not in PROVIDERS:
        raise PriceError(f"source must be one of {sorted(PROVIDERS)}")
    if not isinstance(bars, list) or not bars:
        raise PriceError("bars must be a non-empty list")
    cleaned = []
    for bar in bars:
        if not isinstance(bar, dict) or "bar_date" not in bar or bar.get("close") is None:
            continue
        cleaned.append({
            "bar_date": str(bar["bar_date"]),
            "close": _to_float(bar.get("close")),
            "open": _to_float(bar.get("open")),
            "high": _to_float(bar.get("high")),
            "low": _to_float(bar.get("low")),
            "volume": _to_float(bar.get("volume")),
        })
    cleaned = [bar for bar in cleaned if bar["close"] is not None]
    if not cleaned:
        raise PriceError("no valid bars to store")
    payload = json.dumps(cleaned, sort_keys=True)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    result = {"source": "F34", "state": "research", "provider": source, "symbol": symbol,
              "instrument": instrument, "bars": len(cleaned), "content_sha256": digest}
    if not execute:
        return {**result, "status": "preview", "first": cleaned[0], "last": cleaned[-1]}
    with connect() as conn:
        for bar in cleaned:
            conn.execute(
                """INSERT INTO price_bar(source, symbol, instrument, bar_date, close,
                                         open, high, low, volume, content_sha256)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                   ON CONFLICT (source, symbol, bar_date) DO UPDATE
                     SET close = EXCLUDED.close, open = EXCLUDED.open, high = EXCLUDED.high,
                         low = EXCLUDED.low, volume = EXCLUDED.volume,
                         content_sha256 = EXCLUDED.content_sha256, retrieved_at = now()""",
                (source, symbol, instrument, bar["bar_date"], bar["close"], bar["open"],
                 bar["high"], bar["low"], bar["volume"], digest),
            )
    return {**result, "status": "stored"}


def refresh_prices(symbol: str, *, source: str = DEFAULT_PROVIDER, instrument: str | None = None,
                   execute: bool = False, fetch_bytes=None) -> dict:
    bars = fetch_prices(symbol, source=source, fetch_bytes=fetch_bytes)
    return import_prices(symbol, bars, source=source, instrument=instrument, execute=execute)


def price_series(symbol: str, *, start: str | None = None, end: str | None = None,
                 source: str | None = None) -> list[dict]:
    """Return stored bars for a symbol, oldest first, optionally date-bounded."""
    symbol = _check_symbol(symbol)
    with connect() as conn:
        rows = conn.execute(
            """SELECT bar_date, close, source FROM price_bar
               WHERE symbol = %s
                 AND (%s::text IS NULL OR source = %s)
                 AND (%s::date IS NULL OR bar_date >= %s)
                 AND (%s::date IS NULL OR bar_date <= %s)
               ORDER BY bar_date""",
            (symbol, source, source, start, start, end, end),
        ).fetchall()
    return [
        {"bar_date": str(row[0]), "close": float(row[1]), "source": str(row[2])}
        for row in rows
        if row[1] is not None
    ]
