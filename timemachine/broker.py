"""Paper broker that fills orders ONLY against the real recorded bars.

Fill rules (honest, no look-ahead):
* An order placed at sim time T can only trade in bars that START at or after
  the next minute boundary — trades already printed can't be taken back.
* MARKET: fills at that bar's open +/- slippage (we have no historical bid/ask).
* LIMIT: checked once the bar is complete. Buy fills if the bar's low <= limit,
  at min(limit, open). Sell fills if high >= limit, at max(limit, open).
* Size is capped by the REAL volume of each bar (x participation). A minute in
  which the contract did not trade cannot fill you at all.
* Your orders do not move the historical market (no market impact).
"""
from __future__ import annotations

import bisect
import itertools
import math
from dataclasses import dataclass, field, asdict
from typing import Optional, Protocol


class DataView(Protocol):
    def bars(self, inst: str): ...
    def instrument(self, inst: str) -> dict: ...
    def ltp(self, inst: str, sim: float) -> Optional[float]: ...
    def underlying_price(self, inst: str, sim: float) -> Optional[float]: ...


@dataclass
class BrokerConfig:
    currency: str = "USD"
    tick: float = 0.01
    fee_per_contract: float = 0.0
    fee_per_order: float = 0.0
    fee_pct_sell_turnover: float = 0.0
    # stocks: brokerage = min(per order, cap % of turnover) + % of sell turnover (taxes)
    eq_fee_per_order: float = 0.0
    eq_fee_cap_pct: float = 0.0
    eq_fee_pct_sell: float = 0.0
    slippage_pct: float = 0.5          # % of price added to MARKET fills (min one tick)
    participation: float = 1.0         # max share of each bar's real volume you can take
    short_margin_pct: float = 0.20
    short_margin_min_pct: float = 0.10
    short_stock_margin_pct: float = 0.50


@dataclass
class Order:
    id: int
    inst: str
    side: str            # BUY / SELL
    qty: int             # contracts (lots) or shares
    type: str            # MKT / LMT
    limit: Optional[float]
    created: float
    next_bar_t: int
    status: str = "OPEN"  # OPEN, PARTIAL, FILLED, CANCELLED, REJECTED
    filled: int = 0
    avg_fill: float = 0.0
    fees: float = 0.0
    note: str = ""


@dataclass
class Fill:
    order_id: int
    inst: str
    side: str
    qty: int
    price: float
    t: float
    fees: float


@dataclass
class Position:
    inst: str
    qty: int = 0
    avg: float = 0.0
    mult: float = 1.0
    realized: float = 0.0


class Broker:
    def __init__(self, data: DataView, cash: float, cfg: BrokerConfig):
        self.data = data
        self.cfg = cfg
        self.start_cash = float(cash)
        self.cash = float(cash)
        self.positions: dict[str, Position] = {}
        self.orders: list[Order] = []
        self.fills: list[Fill] = []
        self.fees_paid = 0.0
        self._ids = itertools.count(1)
        self._used_vol: dict[tuple[str, int], float] = {}

    # ----------------------------------------------------------- valuation
    def mark(self, inst: str, sim: float) -> Optional[float]:
        p = self.data.ltp(inst, sim)
        if p is None:
            pos = self.positions.get(inst)
            return pos.avg if pos else None
        return p

    def equity(self, sim: float, positions=None, cash=None) -> float:
        positions = self.positions if positions is None else positions
        cash = self.cash if cash is None else cash
        val = 0.0
        for p in positions.values():
            if p.qty:
                m = self.mark(p.inst, sim)
                val += p.qty * (m if m is not None else p.avg) * p.mult
        return cash + val

    def margin_required(self, sim: float, positions=None) -> float:
        """Margin blocked for short positions, on top of the sale proceeds (which stay in cash
        but are already offset in equity by the position's negative value)."""
        positions = self.positions if positions is None else positions
        req = 0.0
        for p in positions.values():
            if p.qty >= 0:
                continue
            info = self.data.instrument(p.inst)
            m = self.mark(p.inst, sim) or p.avg
            S = self.data.underlying_price(p.inst, sim) if info.get("is_option") else None
            if info.get("is_option") and S:
                K = info["strike"]
                otm = max(K - S, 0.0) if info["right"] == "C" else max(S - K, 0.0)
                per_unit = max(self.cfg.short_margin_pct * S - otm, self.cfg.short_margin_min_pct * S)
            else:
                per_unit = m * self.cfg.short_stock_margin_pct
            req += per_unit * p.mult * abs(p.qty)
        return req

    # --------------------------------------------------------------- fees
    def _fees(self, order: Order, qty: int, price: float, mult: float) -> float:
        if not self.data.instrument(order.inst).get("is_option"):
            turnover = qty * price * mult
            f = self.cfg.eq_fee_per_order if order.filled == 0 else 0.0  # brokerage once per order
            if self.cfg.eq_fee_cap_pct > 0:
                f = min(f, self.cfg.eq_fee_cap_pct * turnover)
            if order.side == "SELL":
                f += self.cfg.eq_fee_pct_sell * turnover
            return round(f, 4)
        f = self.cfg.fee_per_contract * qty
        if order.filled == 0:
            f += self.cfg.fee_per_order
        if order.side == "SELL":
            f += self.cfg.fee_pct_sell_turnover * qty * price * mult
        return round(f, 4)

    # ------------------------------------------------------------- orders
    def place(self, inst: str, side: str, qty: int, otype: str, limit: Optional[float], sim: float) -> Order:
        side, otype = side.upper(), otype.upper()
        oid = next(self._ids)
        next_bar = int(math.ceil(sim / 60.0) * 60)
        o = Order(oid, inst, side, int(qty), otype, float(limit) if limit not in (None, "") else None, sim, next_bar)
        self.orders.append(o)
        info = self.data.instrument(inst)
        err = None
        if side not in ("BUY", "SELL"):
            err = "Side must be BUY or SELL"
        elif o.qty <= 0:
            err = "Quantity must be positive"
        elif otype not in ("MKT", "LMT"):
            err = "Type must be MKT or LMT"
        elif otype == "LMT" and (o.limit is None or o.limit <= 0):
            err = "Limit price required"
        elif not info.get("tradable", True):
            err = "This instrument (an index) is not directly tradable — trade its options."
        if err is None:
            ref = o.limit if otype == "LMT" else self.data.ltp(inst, sim)
            if ref is not None:  # if nothing has traded yet, it is checked again at fill time
                err = self._affordability_error(o, o.qty, ref, sim)
        if err:
            o.status, o.note = "REJECTED", err
        return o

    def cancel(self, oid: int) -> bool:
        for o in self.orders:
            if o.id == oid and o.status in ("OPEN", "PARTIAL"):
                o.status = "CANCELLED" if o.filled == 0 else "PARTIAL-CANCELLED"
                return True
        return False

    def _affordability_error(self, o: Order, qty: int, price: float, sim: float) -> Optional[str]:
        info = self.data.instrument(o.inst)
        mult = info.get("multiplier", 1.0)
        cur = self.positions.get(o.inst)
        signed = qty if o.side == "BUY" else -qty
        if cur and cur.qty and (cur.qty > 0) != (signed > 0) and abs(signed) <= abs(cur.qty):
            return None  # closing / reducing a position is always allowed
        positions = {k: Position(**asdict(v)) for k, v in self.positions.items()}
        p = positions.setdefault(o.inst, Position(o.inst, 0, 0.0, mult))
        p.avg = price if p.qty == 0 else p.avg
        p.qty += signed
        cash_after = self.cash - signed * price * mult - self._fees(o, qty, price, mult)
        if cash_after < -1e-6:
            need = -cash_after
            return f"Insufficient cash: short by {need:,.2f} {self.cfg.currency}"
        eq = self.equity(sim, positions, cash_after)
        mr = self.margin_required(sim, positions)
        if mr > eq + 1e-6:
            return f"Insufficient margin: need {mr:,.0f}, equity {eq:,.0f} {self.cfg.currency}"
        return None

    # -------------------------------------------------------------- fills
    def process(self, sim: float) -> list[Fill]:
        new: list[Fill] = []
        for o in self.orders:
            if o.status not in ("OPEN", "PARTIAL"):
                continue
            bars = self.data.bars(o.inst)
            if bars is None:
                continue  # not loaded yet
            info = self.data.instrument(o.inst)
            mult = info.get("multiplier", 1.0)
            vol_div = info.get("vol_divisor", 1.0)
            ts = [b.t for b in bars]
            i = bisect.bisect_left(ts, o.next_bar_t)
            while i < len(bars) and o.status in ("OPEN", "PARTIAL"):
                b = bars[i]
                if o.type == "MKT":
                    if b.t > sim:
                        break
                    slip = b.o * self.cfg.slippage_pct / 100.0
                    if self.cfg.slippage_pct > 0:
                        slip = max(slip, self.cfg.tick)  # at least one tick when slippage is on
                    px = b.o + slip if o.side == "BUY" else max(b.o - slip, self.cfg.tick)
                else:
                    if b.t + 60 > sim:
                        break
                    px = None
                    if o.side == "BUY" and b.l <= o.limit:
                        px = min(o.limit, b.o)
                    elif o.side == "SELL" and b.h >= o.limit:
                        px = max(o.limit, b.o)
                o.next_bar_t = b.t + 60
                i += 1
                if px is None:
                    continue
                px = round(round(px / self.cfg.tick) * self.cfg.tick, 6)
                key = (o.inst, b.t)
                avail = math.floor((b.v / vol_div) * self.cfg.participation - self._used_vol.get(key, 0.0))
                qty = min(o.qty - o.filled, avail)
                if qty <= 0:
                    continue
                err = self._affordability_error(o, qty, px, sim)
                if err:
                    o.status = "REJECTED" if o.filled == 0 else "PARTIAL-CANCELLED"
                    o.note = f"At fill time: {err}"
                    break
                self._used_vol[key] = self._used_vol.get(key, 0.0) + qty
                fee = self._fees(o, qty, px, mult)
                f = Fill(o.id, o.inst, o.side, qty, px, max(b.t, o.created), fee)
                self._apply(f, mult)
                o.avg_fill = (o.avg_fill * o.filled + px * qty) / (o.filled + qty)
                o.filled += qty
                o.fees += fee
                o.status = "FILLED" if o.filled >= o.qty else "PARTIAL"
                new.append(f)
        return new

    def _apply(self, f: Fill, mult: float) -> None:
        p = self.positions.setdefault(f.inst, Position(f.inst, 0, 0.0, mult))
        signed = f.qty if f.side == "BUY" else -f.qty
        self.cash -= signed * f.price * mult + f.fees
        self.fees_paid += f.fees
        if p.qty == 0 or (p.qty > 0) == (signed > 0):
            p.avg = (p.avg * abs(p.qty) + f.price * abs(signed)) / (abs(p.qty) + abs(signed))
            p.qty += signed
        else:
            closed = min(abs(p.qty), abs(signed))
            p.realized += closed * (f.price - p.avg) * mult * (1 if p.qty > 0 else -1)
            p.qty += signed
            if p.qty == 0:
                p.avg = 0.0
            elif (p.qty > 0) == (signed > 0):  # flipped through zero
                p.avg = f.price
        self.fills.append(f)

    # -------------------------------------------------------- end of day
    def settle(self, sim: float, settle_prices: dict[str, float]) -> None:
        """Cancel working orders and close every position at its settlement price."""
        for o in self.orders:
            if o.status in ("OPEN", "PARTIAL"):
                o.status = "CANCELLED" if o.filled == 0 else "PARTIAL-CANCELLED"
                o.note = o.note or "Session ended"
        for inst, p in self.positions.items():
            if p.qty == 0:
                continue
            px = settle_prices.get(inst)
            if px is None:
                px = self.mark(inst, sim) or p.avg
            f = Fill(0, inst, "SELL" if p.qty > 0 else "BUY", abs(p.qty), px, sim, 0.0)
            self._apply(f, p.mult)

    def realized_pnl(self) -> float:
        return sum(p.realized for p in self.positions.values())
