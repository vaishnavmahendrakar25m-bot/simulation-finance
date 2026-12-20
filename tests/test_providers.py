"""Parsing tests for the real-data connectors using response shapes from their docs
(no network needed)."""
from datetime import date

from timemachine.providers.polygon import PolygonProvider
from timemachine.providers.upstox import UpstoxProvider


def test_upstox_candles_parse_and_session_filter(tmp_path, monkeypatch):
    monkeypatch.setattr("timemachine.providers.base.CACHE_DIR", tmp_path)
    p = UpstoxProvider({})
    payload = {"status": "success", "data": {"candles": [
        ["2025-01-02T09:16:00+05:30", 101, 103, 100, 102, 1500, 90000],
        ["2025-01-02T09:15:00+05:30", 100, 101, 99, 101, 3000, 88000],
        ["2025-01-02T15:30:00+05:30", 1, 1, 1, 1, 1, 1],  # after the close -> dropped
    ]}}
    monkeypatch.setattr(p, "_get", lambda url, params=None: payload)
    bars = p._candles("NSE_FO|12345", date(2025, 1, 2))
    assert [b.o for b in bars] == [100, 101]          # sorted ascending, session only
    assert bars[0].oi == 88000 and bars[0].v == 3000
    assert bars[0].t == 1735789500                    # 09:15 IST in UTC epoch


def test_polygon_aggs_parse(monkeypatch, tmp_path):
    monkeypatch.setattr("timemachine.providers.base.CACHE_DIR", tmp_path)
    p = PolygonProvider({"polygon_api_key": "x"})
    t930 = 1735828200000  # 2025-01-02 09:30 ET in ms
    payload = {"results": [
        {"t": t930 - 60000, "o": 1, "h": 1, "l": 1, "c": 1, "v": 5},   # pre-market -> dropped
        {"t": t930, "o": 2.5, "h": 2.7, "l": 2.4, "c": 2.6, "v": 120},
    ]}
    monkeypatch.setattr(p, "_get", lambda url, params=None: payload)
    bars = p._aggs("O:SPY250103C00590000", date(2025, 1, 2))
    assert len(bars) == 1 and bars[0].t == t930 // 1000 and bars[0].v == 120


def _groww(monkeypatch, tmp_path, responses):
    from timemachine.providers.groww import GrowwProvider
    monkeypatch.setattr("timemachine.providers.base.CACHE_DIR", tmp_path)
    p = GrowwProvider({"groww_access_token": "t"})
    calls = []

    def fake_get(path, params):
        calls.append((path, dict(params)))
        return responses(path, params)
    monkeypatch.setattr(p, "_get", fake_get)
    p._lots = {"UND:NIFTY": 65.0}
    return p, calls


def test_groww_candles_accept_iso_and_epoch(monkeypatch, tmp_path):
    payload = {"candles": [
        ["2025-01-02T09:15:00", 100, 101, 99, 100.5, 3000, 88000],   # naive ISO = IST
        [1735789560, 100.5, 102, 100, 101, 1500, None],              # epoch seconds (09:16 IST)
        ["2025-01-02T15:30:00", 1, 1, 1, 1, 1, 1],                   # after close -> dropped
    ]}
    p, calls = _groww(monkeypatch, tmp_path, lambda path, params: payload)
    bars = p._candles("NSE-NIFTY-02Jan25-24000-CE", "FNO", date(2025, 1, 2))
    assert [b.t for b in bars] == [1735789500, 1735789560]
    assert bars[0].oi == 88000 and bars[1].oi is None
    path, params = calls[0]
    assert path == "/historical/candles" and params["candle_interval"] == "1minute"
    assert params["start_time"] == "2025-01-02 09:15:00" and params["segment"] == "FNO"


def test_groww_contracts_filter_and_lot_fallback(monkeypatch, tmp_path):
    def resp(path, params):
        if path == "/historical/expiries":
            return {"expiries": ["2024-12-26", "2025-01-02", "2025-01-09", "2025-06-26"]}
        return {"contracts": ["NSE-NIFTY-02Jan25-24000-CE", "NSE-NIFTY-02Jan25-24000-PE",
                              "NSE-NIFTY-02Jan25-30000-CE", "junk"]}
    p, calls = _groww(monkeypatch, tmp_path, resp)
    cs = p.contracts("NIFTY", date(2025, 1, 2), 24100)
    exps = sorted({c.expiry for c in cs})
    assert exps == ["2025-01-02", "2025-01-09"]                  # past + far expiries dropped
    assert {(c.strike, c.right) for c in cs} == {(24000.0, "C"), (24000.0, "P")}  # 30000 outside band
    assert all(c.multiplier == 65.0 for c in cs)                  # expired contract -> underlying lot
    assert cs[0].id == "NSE-NIFTY-02Jan25-24000-CE" and cs[0].label == "NIFTY 02JAN 24000 CE"
