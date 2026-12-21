"""SYNTHETIC demo data — for trying the app offline. NOT real market data.

Deterministic per (symbol, date) so a "replayed" demo day is always the same.
"""
from __future__ import annotations

import hashlib
import math
import random
from datetime import date, datetime, timedelta

from .base import Bar, Contract, Provider, US_MARKET, IN_MARKET
from ..pricing import bs_price

DEMO_PRICES = {"NIFTY": 24500.0, "BANKNIFTY": 52000.0, "RELIANCE": 1300.0, "TCS": 3400.0, "INFY": 1600.0,
               "HDFCBANK": 1700.0, "ICICIBANK": 1250.0, "SBIN": 800.0, "MSFT": 450.0, "NVDA": 180.0,
               "SPY": 600.0, "QQQ": 520.0, "AAPL": 230.0, "TSLA": 350.0}
IN_LOTS = {"NIFTY": 75, "BANKNIFTY": 35}


class DemoProvider(Provider):
    key = "demo"
    title = "Demo (synthetic data, works offline)"
    real_data = False

    def __init__(self, settings: dict):
        super().__init__(settings)
        self.market = IN_MARKET if settings.get("demo_market", "US") == "IN" else US_MARKET
        self._und_cache: dict = {}

    def _rng(self, *parts) -> random.Random:
        seed = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
        return random.Random(int(seed[:16], 16))

    def underlying_tradable_for(self, symbol: str) -> bool:
        return symbol.upper() not in ("NIFTY", "BANKNIFTY")

    def underlying_bars(self, symbol: str, d: date) -> list[Bar]:
        symbol = symbol.upper()
        k = (symbol, d)
        if k in self._und_cache:
            return self._und_cache[k]
        rng = self._rng("und", symbol, d)
        price = DEMO_PRICES.get(symbol, 100.0 + rng.random() * 200) * (1 + rng.uniform(-0.03, 0.03))
        start, end = self.market.session_bounds(d)
        n = (end - start) // 60
        vol_annual = 0.14 if symbol in ("NIFTY", "SPY") else 0.25
        sig_min = vol_annual / math.sqrt(252 * n)
        drift = rng.gauss(0, 0.004) / n
        bars = []
        base_vol = 2_000_000 if not self.underlying_tradable_for(symbol) else 50_000
        for i in range(n):
            o = price
            path = [o]
            for _ in range(4):
                path.append(path[-1] * math.exp(drift / 4 + sig_min / 2 * rng.gauss(0, 1)))
            c = path[-1]
            u = i / max(n - 1, 1)
            vshape = 1.0 + 2.5 * (u - 0.5) ** 2 * 4  # U-shaped intraday volume
            v = int(base_vol * vshape * rng.uniform(0.5, 1.5) / 100)
            bars.append(Bar(start + 60 * i, round(o, 2), round(max(path), 2), round(min(path), 2), round(c, 2), v))
            price = c
        self._und_cache[k] = bars
        return bars

    def _expiries(self, d: date) -> list[date]:
        wd = 4 if self.market.code == "US" else 1  # Friday (US) / Tuesday (NIFTY weekly)
        first = d + timedelta(days=(wd - d.weekday()) % 7)
        exps = [first + timedelta(days=7 * i) for i in range(4)]
        if self.market.code == "US" and d not in exps:
            exps.insert(0, d)  # daily 0DTE like SPY
        return exps

    def contracts(self, symbol: str, d: date, ref_price: float) -> list[Contract]:
        symbol = symbol.upper()
        step = 50 if ref_price > 10000 else (10 if ref_price > 1000 else (5 if ref_price > 200 else 1))
        if symbol == "BANKNIFTY":
            step = 100
        atm = round(ref_price / step) * step
        mult = IN_LOTS.get(symbol, 500 if self.market.code == "IN" else 100)
        if self.market.code == "IN" and symbol not in IN_LOTS:
            mult = 500
        out = []
        for e in self._expiries(d):
            for i in range(-15, 16):
                k = atm + i * step
                for right in ("C", "P"):
                    cid = f"DEMO:{symbol}:{e.isoformat()}:{right}:{k:g}"
                    out.append(Contract(cid, symbol, e.isoformat(), float(k), right, float(mult),
                                        f"{symbol} {e.strftime('%d%b%y').upper()} {k:g} {'CE' if right == 'C' and self.market.code == 'IN' else ('PE' if self.market.code == 'IN' else right)}"))
        return out

    def option_bars(self, c: Contract, d: date) -> list[Bar]:
        und = self.underlying_bars(c.underlying, d)
        if not und:
            return []
        rng = self._rng("opt", c.id, d)
        r = self.market.risk_free_rate
        exp_close = datetime.combine(date.fromisoformat(c.expiry), self.market.close, self.market.tz).timestamp()
        S0 = und[0].o
        base_iv = 0.13 if c.underlying in ("NIFTY", "SPY", "BANKNIFTY") else 0.28
        tick = self.market.tick
        bars = []
        for b in und:
            m = math.log(c.strike / S0)
            iv = base_iv + 0.9 * m * m + (-0.15 * m) + rng.gauss(0, 0.003)
            T = max(exp_close - (b.t + 60), 0) / (365 * 86400)
            prices = []
            for S in (b.o, b.h, b.l, b.c):
                p = bs_price(S, c.strike, T, r, max(iv, 0.05), c.right)
                prices.append(max(round(p / tick) * tick, tick))
            moneyness = abs(c.strike - b.c) / b.c
            liquidity = math.exp(-moneyness * 60)
            if rng.random() > 0.15 + 0.85 * liquidity:
                continue  # no trade in this minute (illiquid strike)
            lots = max(1, int(rng.expovariate(1 / (1 + 400 * liquidity))))
            o, hi, lo, cl = prices
            bars.append(Bar(b.t, round(o, 2), round(max(prices), 2), round(min(prices), 2), round(cl, 2),
                            float(lots * c.multiplier if self.market.code == "IN" else lots)))
        return bars
