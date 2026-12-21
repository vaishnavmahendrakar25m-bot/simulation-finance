import math
import time
from datetime import date

import pytest

from timemachine.broker import Broker, BrokerConfig
from timemachine.clock import SimClock
from timemachine.pricing import bs_price, implied_vol
from timemachine.providers.base import Bar, previous_trading_day, US_MARKET
from timemachine.providers.demo import DemoProvider
from timemachine.session import Session, Series


class FakeData:
    """One option 'OPT' (multiplier 100, strike 100 call) + underlying."""

    def __init__(self, bars, S=100.0):
        self._bars = {"OPT": bars}
        self.S = S

    def bars(self, inst):
        return self._bars.get(inst)

    def instrument(self, inst):
        return {"multiplier": 100.0, "is_option": True, "strike": 100.0, "right": "C",
                "vol_divisor": 1.0, "tradable": True}

    def ltp(self, inst, sim):
        return Series(self._bars[inst]).ltp(sim)[0]

    def underlying_price(self, inst, sim):
        return self.S


M = 1_000_020  # a minute boundary (divisible by 60)
T0 = M + 20   # mid-minute on purpose


def bar(i, o, h, l, c, v):
    return Bar(M + 60 * i, o, h, l, c, v)


def test_pricing_roundtrip():
    p = bs_price(100, 105, 0.1, 0.05, 0.3, "C")
    assert math.isclose(implied_vol(p, 100, 105, 0.1, 0.05, "C"), 0.3, abs_tol=1e-4)


def test_previous_trading_day_skips_weekend():
    assert previous_trading_day(US_MARKET, date(2026, 12, 20)) == date(2026, 12, 18)  # Sun -> Fri
    assert previous_trading_day(US_MARKET, date(2026, 12, 21)) == date(2026, 12, 18)  # Mon -> Fri
    assert previous_trading_day(US_MARKET, date(2026, 12, 23)) == date(2026, 12, 22)


def test_clock_only_moves_forward():
    now = [0.0]
    c = SimClock(1000, 2000, wall=lambda: now[0])
    c.set_speed(10)
    c.play()
    now[0] = 5
    assert c.now() == 1050
    c.jump_to(900)  # backwards ignored
    assert c.now() == 1050
    c.advance(10_000)
    assert c.now() == 2000 and not c.running


def test_market_order_fills_next_bar_open_with_volume_cap():
    bars = [bar(0, 1.0, 1.1, 0.9, 1.0, 50), bar(1, 2.0, 2.2, 1.9, 2.1, 3), bar(2, 2.1, 2.2, 2.0, 2.1, 10)]
    b = Broker(FakeData(bars), 100_000, BrokerConfig(slippage_pct=0.0, tick=0.01))
    o = b.place("OPT", "BUY", 5, "MKT", None, T0)  # mid-minute 0 -> eligible from bar 1
    b.process(M + 60)  # bar 1 started
    assert o.filled == 3 and o.status == "PARTIAL"           # only 3 traded in that minute
    assert b.fills[0].price == 2.0                              # bar-1 open, not bar-0 info
    b.process(M + 121)
    assert o.status == "FILLED" and o.filled == 5
    assert math.isclose(b.cash, 100_000 - (3 * 2.0 + 2 * 2.1) * 100)


def test_no_trades_means_no_fill():
    bars = [bar(0, 1.0, 1.0, 1.0, 1.0, 5)]  # nothing after bar 0
    b = Broker(FakeData(bars), 100_000, BrokerConfig())
    o = b.place("OPT", "BUY", 1, "MKT", None, T0)
    b.process(M + 3600)
    assert o.filled == 0 and o.status == "OPEN"


def test_limit_order_needs_price_to_trade_through():
    bars = [bar(0, 1.0, 1.0, 1.0, 1.0, 5), bar(1, 1.5, 1.6, 1.3, 1.4, 10), bar(2, 1.3, 1.3, 1.1, 1.2, 10)]
    b = Broker(FakeData(bars), 100_000, BrokerConfig())
    o = b.place("OPT", "BUY", 2, "LMT", 1.2, T0)
    b.process(M + 120)  # bar 1 complete, low 1.3 > 1.2
    assert o.filled == 0
    b.process(M + 180)  # bar 2 low 1.1 <= 1.2 -> fill at limit
    assert o.filled == 2 and b.fills[-1].price == 1.2


def test_insufficient_cash_rejected_and_pnl():
    bars = [bar(0, 10.0, 10.0, 10.0, 10.0, 100), bar(1, 10.0, 10, 10, 10, 100), bar(2, 12.0, 12, 12, 12, 100)]
    b = Broker(FakeData(bars), 1_500, BrokerConfig(slippage_pct=0.0))
    assert b.place("OPT", "BUY", 2, "MKT", None, M + 30).status == "REJECTED"   # needs 2000
    o = b.place("OPT", "BUY", 1, "MKT", None, M + 30)
    b.process(M + 61)
    assert o.status == "FILLED"
    s = b.place("OPT", "SELL", 1, "MKT", None, M + 90)
    b.process(M + 121)
    assert s.status == "FILLED"
    assert math.isclose(b.realized_pnl(), 200.0) and math.isclose(b.cash, 1_700.0)


def test_demo_session_end_to_end():
    p = DemoProvider({"demo_market": "IN"})
    s = Session(p, ["NIFTY", "RELIANCE"], date(2026, 12, 18), 500_000, auto_date=False,
                overrides={"slippage_pct": 0})
    for _ in range(100):
        if s.status != "loading":
            break
        time.sleep(0.05)
    assert s.status == "ready", s.error
    st = s.state()
    assert [x["symbol"] for x in st["symbols"]] == ["NIFTY", "RELIANCE"]
    s.ensure_options("NIFTY")
    for _ in range(200):
        if s.symbols["NIFTY"].opt_status == "ready" and s.symbols["RELIANCE"].status == "ready":
            break
        time.sleep(0.02)
    exp = s.symbols["NIFTY"].expiries[0]
    for _ in range(200):
        ch = s.chain("NIFTY", exp)
        if all(r.get("call", {}).get("loaded") for r in ch["rows"]):
            break
        time.sleep(0.05)
    s.clock.advance(30 * 60)
    ch = s.chain("NIFTY", exp)
    atm = min(ch["rows"], key=lambda r: abs(r["strike"] - ch["spot"]))
    cid = atm["call"]["id"]
    with s.lock:
        o = s.broker.place(cid, "BUY", 1, "MKT", None, s.clock.now())
    s.clock.advance(5 * 60)
    s.tick()
    assert o.status == "FILLED", o.note
    # the index itself cannot be traded, but a stock can
    assert s.broker.place("EQ:NIFTY", "BUY", 1, "MKT", None, s.clock.now()).status == "REJECTED"
    with s.lock:
        so = s.broker.place("EQ:RELIANCE", "BUY", 10, "MKT", None, s.clock.now())
    s.clock.advance(120)
    s.tick()
    assert so.status == "FILLED", so.note
    assert s.broker.positions["EQ:RELIANCE"].qty == 10
    s.clock.jump_to(s.clock.end)
    s.tick()
    assert s.settled and all(p.qty == 0 for p in s.broker.positions.values())
    assert s.summary["trades"] == 2 and s.summary["symbol"] == "NIFTY, RELIANCE"
    s.stop()


def test_no_lookahead_in_series():
    bars = [bar(0, 1, 2, 0.5, 1.5, 10), bar(1, 3, 4, 2, 3.5, 10)]
    sr = Series(bars)
    assert sr.ltp(M - 1)[0] is None
    assert sr.ltp(M + 30)[0] == 1        # only the open of the running minute is known
    assert sr.ltp(M + 60)[0] == 3        # bar 1 just opened
    assert sr.volume(M + 90) == 10       # bar 1 not complete -> not counted
    assert len(sr.visible(M + 90)) == 1


class StockData(FakeData):
    def instrument(self, inst):
        return {"multiplier": 1.0, "is_option": False, "vol_divisor": 1.0, "tradable": True, "symbol": "X"}


def test_stock_fees_and_short_margin():
    bars = [bar(0, 100, 100, 100, 100, 10_000), bar(1, 100, 100, 100, 100, 10_000),
            bar(2, 100, 100, 100, 100, 10_000)]
    cfg = BrokerConfig(slippage_pct=0, eq_fee_per_order=20, eq_fee_cap_pct=0.001, eq_fee_pct_sell=0.00025)
    b = Broker(StockData(bars), 10_000, cfg)
    o = b.place("OPT", "BUY", 50, "MKT", None, M + 30)          # 5,000 turnover
    b.process(M + 61)
    assert o.status == "FILLED" and math.isclose(o.fees, 5.0)  # min(20, 0.1% of 5,000)
    s = b.place("OPT", "SELL", 150, "MKT", None, M + 90)        # sell 50, then short 100
    b.process(M + 121)
    assert s.status == "FILLED" and b.positions["OPT"].qty == -100
    # short 100 @ 100 with 50% margin -> 5,000 blocked; proceeds are not double counted
    assert math.isclose(b.margin_required(M + 121), 5_000.0)
