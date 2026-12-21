"""A replay session: one past trading day, a watchlist of stocks/indices (with their
options), and one paper account."""
from __future__ import annotations

import bisect
import itertools
import queue
import threading
import traceback
from dataclasses import asdict
from datetime import date, datetime
from typing import Optional

from .broker import Broker, BrokerConfig
from .clock import SimClock
from .pricing import greeks, implied_vol
from .providers import Bar, Contract, Provider, ProviderError
from .providers.base import step_back_trading_day

EQ = "EQ:"  # instrument id prefix for a stock / index itself


def eq_id(symbol: str) -> str:
    return EQ + symbol


class Series:
    """Bars of one instrument with fast 'as of sim time' lookups."""

    def __init__(self, bars: list[Bar]):
        self.bars = bars
        self.ts = [b.t for b in bars]
        self.cumvol = list(itertools.accumulate(b.v for b in bars))

    def completed_index(self, sim: float) -> int:
        """Index of the last bar fully finished by ``sim`` (-1 if none)."""
        return bisect.bisect_right(self.ts, sim - 60) - 1

    def ltp(self, sim: float) -> tuple[Optional[float], Optional[int]]:
        i = self.completed_index(sim)
        nxt = i + 1
        if nxt < len(self.bars) and self.bars[nxt].t <= sim:
            # the current minute has started: its opening trade is already public
            return self.bars[nxt].o, self.bars[nxt].t
        if i >= 0:
            return self.bars[i].c, self.bars[i].t + 59
        return None, None

    def volume(self, sim: float) -> float:
        i = self.completed_index(sim)
        return self.cumvol[i] if i >= 0 else 0.0

    def oi(self, sim: float) -> Optional[float]:
        i = self.completed_index(sim)
        while i >= 0:
            if self.bars[i].oi is not None:
                return self.bars[i].oi
            i -= 1
        return None

    def visible(self, sim: float) -> list[Bar]:
        return self.bars[: self.completed_index(sim) + 1]


class SymbolData:
    """One watchlist symbol: its own minute bars, plus (lazily) its option contracts."""

    def __init__(self, symbol: str):
        self.symbol = symbol
        self.status = "loading"          # loading / ready / error
        self.error: Optional[str] = None
        self.series: Optional[Series] = None
        self.tradable = True
        self.opt_status = "idle"         # idle / loading / ready / none / error
        self.opt_msg: Optional[str] = None
        self.expiries: list[str] = []


class Session:
    def __init__(self, provider: Provider, symbols: list[str], replay_date: date, cash: float,
                 auto_date: bool, overrides: dict):
        self.provider = provider
        clean = []
        for sym in symbols:
            sym = sym.upper().strip()
            if sym and sym not in clean:
                clean.append(sym)
        if not clean:
            raise ProviderError("Enter at least one symbol.")
        self.primary = clean[0]
        self.requested_date = replay_date
        self.date = replay_date
        self.auto_date = auto_date
        self.cash = cash
        self.overrides = dict(overrides)
        self.lot_override = self.overrides.pop("lot_size", None)
        self.status = "loading"
        self.error: Optional[str] = None
        self.warnings: list[str] = []
        self.lock = threading.RLock()
        self.symbols: dict[str, SymbolData] = {sym: SymbolData(sym) for sym in clean}
        self.contracts: dict[str, Contract] = {}
        self.series: dict[str, Series] = {}      # option series by contract id
        self.load_errors: dict[str, str] = {}
        self._queue: queue.PriorityQueue = queue.PriorityQueue()   # option bars
        self._jobs: queue.Queue = queue.Queue()                    # symbol / chain loading
        self._seq = itertools.count()
        self.clock: Optional[SimClock] = None
        self.broker: Optional[Broker] = None
        self.settled = False
        self.summary: Optional[dict] = None
        self.on_settled = None  # callback(summary)
        self._stop = False
        threading.Thread(target=self._load, daemon=True).start()

    # ------------------------------------------------------------ loading
    def _load(self) -> None:
        try:
            sd = self.symbols[self.primary]
            d = self.date
            bars: list[Bar] = []
            for _ in range(8 if self.auto_date else 1):
                bars = self.provider.underlying_bars(self.primary, d)
                if bars or not self.auto_date:
                    break
                d = step_back_trading_day(d)  # exchange holiday — go back one more day
            if not bars:
                raise ProviderError(f"No minute data for {self.primary} on {self.date}. "
                                    f"Market holiday, wrong symbol, or your data plan lacks it.")
            if d != self.date:
                self.warnings.append(f"No trading on {self.date} (holiday) — replaying {d} instead.")
            self.date = d
            self._set_symbol_bars(sd, bars)
            m = self.provider.market
            start, end = m.session_bounds(d)
            cfg = BrokerConfig(currency=m.currency, tick=m.tick, fee_per_contract=m.fee_per_contract,
                               fee_per_order=m.fee_per_order, fee_pct_sell_turnover=m.fee_pct_sell_turnover,
                               eq_fee_per_order=m.eq_fee_per_order, eq_fee_cap_pct=m.eq_fee_cap_pct,
                               eq_fee_pct_sell=m.eq_fee_pct_sell,
                               short_margin_pct=m.short_margin_pct, short_margin_min_pct=m.short_margin_min_pct)
            for k, v in self.overrides.items():
                if hasattr(cfg, k) and v not in (None, ""):
                    setattr(cfg, k, float(v))
            self.clock = SimClock(start, end)
            self.broker = Broker(self, self.cash, cfg)
            self.status = "ready"
            threading.Thread(target=self._worker, daemon=True).start()
            threading.Thread(target=self._job_worker, daemon=True).start()
            for sym in self.symbols:
                if sym != self.primary:
                    self._jobs.put(("symbol", sym))
        except ProviderError as e:
            self.status, self.error = "error", str(e)
        except Exception as e:  # pragma: no cover - surfaced to the UI
            traceback.print_exc()
            self.status, self.error = "error", f"{type(e).__name__}: {e}"

    def _set_symbol_bars(self, sd: SymbolData, bars: list[Bar]) -> None:
        sd.series = Series(bars)
        try:
            sd.tradable = self.provider.underlying_tradable_for(sd.symbol)
        except ProviderError:
            sd.tradable = True
        sd.status = "ready"

    def add_symbol(self, symbol: str) -> SymbolData:
        symbol = symbol.upper().strip()
        if not symbol:
            raise ProviderError("Empty symbol")
        with self.lock:
            if symbol in self.symbols and self.symbols[symbol].status != "error":
                return self.symbols[symbol]
            sd = SymbolData(symbol)
            self.symbols[symbol] = sd
        self._jobs.put(("symbol", symbol))
        return sd

    def remove_symbol(self, symbol: str) -> None:
        if symbol == self.primary:
            raise ProviderError("The first symbol can't be removed.")
        sd = self.symbols.get(symbol)
        if sd is None:
            return
        busy = [i for i, p in self.broker.positions.items() if p.qty and self.instrument(i).get("symbol") == symbol]
        busy += [o.inst for o in self.broker.orders if o.status in ("OPEN", "PARTIAL")
                 and self.instrument(o.inst).get("symbol") == symbol]
        if busy:
            raise ProviderError(f"Close your {symbol} positions and orders first.")
        del self.symbols[symbol]

    def ensure_options(self, symbol: str) -> None:
        sd = self.symbols.get(symbol)
        if sd and sd.status == "ready" and sd.opt_status == "idle":
            sd.opt_status = "loading"
            self._jobs.put(("options", symbol))

    def _job_worker(self) -> None:
        while not self._stop:
            try:
                kind, sym = self._jobs.get(timeout=0.5)
            except queue.Empty:
                continue
            sd = self.symbols.get(sym)
            if sd is None:
                continue
            try:
                if kind == "symbol":
                    bars = self.provider.underlying_bars(sym, self.date)
                    if not bars:
                        raise ProviderError(f"No minute data for {sym} on {self.date}.")
                    self._set_symbol_bars(sd, bars)
                elif kind == "options":
                    self._load_options(sd)
            except ProviderError as e:
                if kind == "symbol":
                    sd.status, sd.error = "error", str(e)
                else:
                    sd.opt_status, sd.opt_msg = "none", str(e)
            except Exception as e:  # pragma: no cover
                traceback.print_exc()
                if kind == "symbol":
                    sd.status, sd.error = "error", f"{type(e).__name__}: {e}"
                else:
                    sd.opt_status, sd.opt_msg = "error", f"{type(e).__name__}: {e}"
            if self._jobs.empty() and self._queue.empty():
                self.provider.status = ""

    def _load_options(self, sd: SymbolData) -> None:
        ref = sd.series.bars[0].o
        contracts = self.provider.contracts(sd.symbol, self.date, ref)
        if not contracts:
            raise ProviderError(f"No options listed for {sd.symbol} — trade the stock itself.")
        if sd.symbol == self.primary and self.lot_override not in (None, "", 0):
            for c in contracts:
                c.multiplier = float(self.lot_override)
        elif any(c.multiplier <= 0 for c in contracts):
            raise ProviderError(f"Lot size for {sd.symbol} is unknown. Put it first in the symbol list "
                                f"and set 'Lot size override' in the start dialog.")
        if self.provider.status.startswith("Note:"):
            self.warnings.append(self.provider.status)
        with self.lock:
            for c in contracts:
                self.contracts[c.id] = c
        sd.expiries = sorted({c.expiry for c in contracts})
        sd.opt_status = "ready"
        self.request_expiry(sd.symbol, sd.expiries[0])

    def _worker(self) -> None:
        while not self._stop:
            try:
                _, _, cid = self._queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if cid in self.series or cid in self.load_errors:
                continue
            c = self.contracts.get(cid)
            if c is None:
                continue
            try:
                self.provider.status = f"Loading {c.label}…"
                self.series[cid] = Series(self.provider.option_bars(c, self.date))
            except ProviderError as e:
                self.load_errors[cid] = str(e)
            except Exception as e:  # pragma: no cover
                self.load_errors[cid] = f"{type(e).__name__}: {e}"
            if self._queue.empty() and self._jobs.empty():
                self.provider.status = ""

    def enqueue(self, cid: str, priority: float) -> None:
        if cid not in self.series and cid not in self.load_errors and cid in self.contracts:
            self._queue.put((priority, next(self._seq), cid))

    def request_expiry(self, symbol: str, expiry: str) -> None:
        sd = self.symbols.get(symbol)
        if not sd or not sd.series:
            return
        S = (self.ltp(eq_id(symbol), self.clock.now()) if self.clock else None) or sd.series.bars[0].o
        cs = sorted((c for c in self.contracts.values() if c.underlying == symbol and c.expiry == expiry),
                    key=lambda c: abs(c.strike - S))
        for rank, c in enumerate(cs):
            self.enqueue(c.id, 10 + rank)

    def stop(self) -> None:
        self._stop = True

    # ------------------------------------------------- DataView (broker)
    def bars(self, inst: str):
        s = self._series(inst)
        if s is None:
            self.enqueue(inst, 0)
            return None
        return s.bars

    def instrument(self, inst: str) -> dict:
        if inst.startswith(EQ):
            sym = inst[len(EQ):]
            sd = self.symbols.get(sym)
            return {"multiplier": 1.0, "is_option": False, "vol_divisor": 1.0, "label": sym, "symbol": sym,
                    "tradable": bool(sd and sd.status == "ready" and sd.tradable)}
        c = self.contracts[inst]
        qty_vol = getattr(self.provider, "option_volume_is_quantity", False) or \
            (not self.provider.real_data and self.provider.market.code == "IN")
        return {"multiplier": c.multiplier, "is_option": True, "strike": c.strike, "right": c.right,
                "expiry": c.expiry, "label": c.label, "tradable": True, "symbol": c.underlying,
                "vol_divisor": c.multiplier if qty_vol else 1.0}

    def known(self, inst: str) -> bool:
        if inst.startswith(EQ):
            return inst[len(EQ):] in self.symbols
        return inst in self.contracts

    def _series(self, inst: str) -> Optional[Series]:
        if inst.startswith(EQ):
            sd = self.symbols.get(inst[len(EQ):])
            return sd.series if sd else None
        return self.series.get(inst)

    def ltp(self, inst: str, sim: float) -> Optional[float]:
        s = self._series(inst)
        return s.ltp(sim)[0] if s else None

    def underlying_price(self, inst: str, sim: float) -> Optional[float]:
        return self.ltp(eq_id(self.instrument(inst)["symbol"]), sim)

    # ------------------------------------------------------------- views
    def _t_years(self, expiry: str, sim: float) -> float:
        m = self.provider.market
        exp_t = datetime.combine(date.fromisoformat(expiry), m.close, m.tz).timestamp()
        return max(exp_t - sim, 0.0) / (365.0 * 86400.0)

    def tick(self) -> float:
        """Advance: compute sim time, run fills, settle at the close."""
        with self.lock:
            sim = self.clock.now()
            self.broker.process(sim)
            if self.clock.finished and not self.settled:
                self._settle()
            return sim

    def _settle(self) -> None:
        end = self.clock.end
        self.broker.process(end)
        prices = {}
        for inst, p in self.broker.positions.items():
            if p.qty and not inst.startswith(EQ):
                c = self.contracts[inst]
                und = self._series(eq_id(c.underlying))
                if c.expiry == self.date.isoformat() and und:
                    S_close = und.bars[-1].c
                    prices[inst] = max(S_close - c.strike, 0) if c.right == "C" else max(c.strike - S_close, 0)
        before = self.broker.equity(end)
        traded = sorted({self.instrument(f.inst)["symbol"] for f in self.broker.fills if f.order_id})
        self.broker.settle(end, prices)
        self.settled = True
        self.summary = {
            "date": self.date.isoformat(), "symbol": ", ".join(traded) or self.primary,
            "provider": self.provider.key,
            "start_cash": self.broker.start_cash, "end_cash": round(self.broker.cash, 2),
            "pnl": round(self.broker.cash - self.broker.start_cash, 2),
            "fees": round(self.broker.fees_paid, 2),
            "trades": len([f for f in self.broker.fills if f.order_id]),
            "equity_before_settle": round(before, 2),
            "expired_settled": len(prices),
            "currency": self.provider.market.currency,
            "real_data": self.provider.real_data,
        }
        if self.on_settled:
            self.on_settled(self.summary)

    def _symbol_view(self, sd: SymbolData, sim: float) -> dict:
        v = {"symbol": sd.symbol, "inst": eq_id(sd.symbol), "status": sd.status, "error": sd.error,
             "tradable": sd.tradable, "opt_status": sd.opt_status, "opt_msg": sd.opt_msg,
             "expiries": sd.expiries}
        if sd.series:
            s = sd.series
            ltp, _ = s.ltp(sim)
            vis = s.visible(sim)
            first = s.bars[0] if s.bars and s.bars[0].t <= sim else None
            v.update({"ltp": ltp, "open": first.o if first else None,
                      "high": max((x.h for x in vis), default=None),
                      "low": min((x.l for x in vis), default=None),
                      "volume": s.volume(sim)})
            if ltp is not None and first:
                v["chg"] = ltp - first.o
                v["chg_pct"] = (ltp / first.o - 1) * 100 if first.o else None
        return v

    def state(self) -> dict:
        base = {"status": self.status, "error": self.error, "symbol": self.primary,
                "provider": self.provider.key, "provider_title": self.provider.title,
                "real_data": self.provider.real_data, "loading_msg": self.provider.status,
                "warnings": self.warnings, "requested_date": self.requested_date.isoformat(),
                "date": self.date.isoformat()}
        if self.status != "ready":
            return base
        sim = self.tick()
        m = self.provider.market
        b = self.broker
        positions = []
        unreal = 0.0
        for inst, p in b.positions.items():
            if not p.qty and not p.realized:
                continue
            info = self.instrument(inst)
            mk = b.mark(inst, sim)
            u = (mk - p.avg) * p.qty * p.mult if p.qty and mk is not None else 0.0
            unreal += u
            positions.append({"inst": inst, "label": info["label"], "kind": "option" if info["is_option"] else "stock",
                              "qty": p.qty, "avg": round(p.avg, 4), "mark": mk, "mult": p.mult,
                              "unrealized": round(u, 2), "realized": round(p.realized, 2)})
        eq = b.equity(sim)
        mr = b.margin_required(sim)
        orders = [dict(asdict(o), label=self.instrument(o.inst)["label"]) for o in reversed(b.orders[-50:])]
        fills = [dict(asdict(f), label=self.instrument(f.inst)["label"]) for f in reversed(b.fills[-50:])]
        base.update({
            "clock": {"sim": sim, "start": self.clock.start, "end": self.clock.end, "speed": self.clock.speed,
                      "running": self.clock.running, "finished": self.clock.finished, "tz": m.timezone},
            "market": {"code": m.code, "currency": m.currency, "tick": m.tick},
            "symbols": [self._symbol_view(sd, sim) for sd in list(self.symbols.values())],
            "account": {"cash": round(b.cash, 2), "equity": round(eq, 2), "margin": round(mr, 2),
                        "buying_power": round(min(b.cash, eq - mr), 2), "start": b.start_cash,
                        "day_pnl": round(eq - b.start_cash, 2), "unrealized": round(unreal, 2),
                        "realized": round(b.realized_pnl(), 2), "fees": round(b.fees_paid, 2)},
            "broker": asdict(b.cfg),
            "positions": positions, "orders": orders, "fills": fills,
            "loaded": {"done": len(self.series) + len(self.load_errors), "total": len(self.contracts)},
            "settled": self.settled, "summary": self.summary,
        })
        return base

    def chain(self, symbol: str, expiry: str) -> dict:
        sim = self.clock.now()
        S = self.ltp(eq_id(symbol), sim)
        r = self.provider.market.risk_free_rate
        T = self._t_years(expiry, sim)
        rows: dict[float, dict] = {}
        for c in list(self.contracts.values()):
            if c.underlying != symbol or c.expiry != expiry:
                continue
            row = rows.setdefault(c.strike, {"strike": c.strike})
            info = self.instrument(c.id)
            s = self.series.get(c.id)
            cell = {"id": c.id, "label": c.label, "mult": c.multiplier, "loaded": s is not None,
                    "error": self.load_errors.get(c.id)}
            if s is not None:
                ltp, lt = s.ltp(sim)
                oi = s.oi(sim)
                cell.update({"ltp": ltp, "last_t": lt, "vol": s.volume(sim) / info["vol_divisor"],
                             "oi": oi / info["vol_divisor"] if oi is not None else None})
                if ltp and S:
                    iv = implied_vol(ltp, S, c.strike, T, r, c.right)
                    cell["iv"] = iv
                    if iv:
                        cell.update(greeks(S, c.strike, T, r, iv, c.right))
            row["call" if c.right == "C" else "put"] = cell
        return {"symbol": symbol, "expiry": expiry, "spot": S, "t_years": T,
                "rows": [rows[k] for k in sorted(rows)]}

    def series_bars(self, inst: str, since: int = 0) -> dict:
        sim = self.clock.now()
        s = self._series(inst)
        if s is None:
            self.enqueue(inst, 0)
            return {"inst": inst, "loaded": False, "bars": []}
        vd = self.instrument(inst)["vol_divisor"]
        out = [{"t": b.t, "o": b.o, "h": b.h, "l": b.l, "c": b.c, "v": b.v / vd} for b in s.visible(sim) if b.t >= since]
        return {"inst": inst, "loaded": True, "bars": out}
