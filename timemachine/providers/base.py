"""Common data types and the interface every market-data provider implements."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Optional
from zoneinfo import ZoneInfo

CACHE_DIR = Path(os.environ.get("TM_CACHE_DIR", Path(__file__).resolve().parents[2] / "data_cache"))


@dataclass
class Bar:
    """One 1-minute bar. ``t`` is the bar START as a UTC epoch in seconds."""
    t: int
    o: float
    h: float
    l: float
    c: float
    v: float
    oi: Optional[float] = None


@dataclass
class Contract:
    id: str               # provider instrument id (unique)
    underlying: str
    expiry: str           # ISO date
    strike: float
    right: str            # "C" or "P"
    multiplier: float     # contract size / lot size
    label: str = ""
    extra: dict = field(default_factory=dict)  # provider-specific (e.g. expired key)


@dataclass
class MarketSpec:
    code: str             # "US" / "IN"
    timezone: str
    open: time
    close: time
    currency: str
    tick: float           # minimum price increment for options
    # broker-model defaults for this market
    fee_per_contract: float = 0.0
    fee_per_order: float = 0.0
    fee_pct_sell_turnover: float = 0.0
    eq_fee_per_order: float = 0.0
    eq_fee_cap_pct: float = 0.0
    eq_fee_pct_sell: float = 0.0
    short_margin_pct: float = 0.20
    short_margin_min_pct: float = 0.10
    risk_free_rate: float = 0.04

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def session_bounds(self, d: date) -> tuple[int, int]:
        tz = self.tz
        start = datetime.combine(d, self.open, tz).timestamp()
        end = datetime.combine(d, self.close, tz).timestamp()
        return int(start), int(end)


US_MARKET = MarketSpec("US", "America/New_York", time(9, 30), time(16, 0), "USD", 0.01,
                       fee_per_contract=0.65, short_margin_pct=0.20, short_margin_min_pct=0.10,
                       risk_free_rate=0.04)
IN_MARKET = MarketSpec("IN", "Asia/Kolkata", time(9, 15), time(15, 30), "INR", 0.05,
                       fee_per_order=20.0, fee_pct_sell_turnover=0.001,
                       eq_fee_per_order=20.0, eq_fee_cap_pct=0.001, eq_fee_pct_sell=0.00025,
                       short_margin_pct=0.12, short_margin_min_pct=0.06, risk_free_rate=0.065)


class ProviderError(Exception):
    pass


class Provider:
    """Interface. All methods return data for ONE replay date only."""
    key: str = "base"
    title: str = "Base"
    market: MarketSpec = US_MARKET
    real_data: bool = True
    underlying_tradable: bool = True

    def __init__(self, settings: dict):
        self.settings = settings
        self.status = ""   # human readable progress message

    # --- to implement -------------------------------------------------
    def underlying_bars(self, symbol: str, d: date) -> list[Bar]:
        raise NotImplementedError

    def contracts(self, symbol: str, d: date, ref_price: float) -> list[Contract]:
        raise NotImplementedError

    def option_bars(self, contract: Contract, d: date) -> list[Bar]:
        raise NotImplementedError

    def underlying_tradable_for(self, symbol: str) -> bool:
        return self.underlying_tradable

    # --- helpers ------------------------------------------------------
    def filter_session(self, bars: list[Bar], d: date) -> list[Bar]:
        start, end = self.market.session_bounds(d)
        out = [b for b in bars if start <= b.t < end]
        out.sort(key=lambda b: b.t)
        return out

    def _cache_path(self, d: date, name: str) -> Path:
        safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in name)
        return CACHE_DIR / self.key / d.isoformat() / f"{safe}.json"

    def cache_get(self, d: date, name: str):
        p = self._cache_path(d, name)
        if p.exists():
            try:
                return json.loads(p.read_text())
            except (OSError, ValueError):
                return None
        return None

    def cache_put(self, d: date, name: str, data) -> None:
        # Only cache completed past sessions: data for them never changes.
        today = datetime.now(self.market.tz).date()
        if d >= today:
            return
        p = self._cache_path(d, name)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(p)

    def cached_bars(self, d: date, name: str, fetch) -> list[Bar]:
        hit = self.cache_get(d, name)
        if hit is not None:
            return [Bar(**b) for b in hit]
        bars = fetch()
        self.cache_put(d, name, [asdict(b) for b in bars])
        return bars


def previous_trading_day(market: MarketSpec, today: Optional[date] = None) -> date:
    """Last weekday strictly before ``today`` (in the market's timezone).
    Exchange holidays are handled later: if a provider returns no bars for the
    day, the session steps back another day."""
    if today is None:
        today = datetime.now(market.tz).date()
    d = today - timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def step_back_trading_day(d: date) -> date:
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d
