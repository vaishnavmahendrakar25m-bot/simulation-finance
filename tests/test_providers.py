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
