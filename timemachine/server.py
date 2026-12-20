"""Local web server for the Options Time Machine."""
from __future__ import annotations

import json
import os
import threading
from datetime import date
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .providers import PROVIDERS, ProviderError, make_provider, previous_trading_day
from .providers.demo import DemoProvider
from .providers.base import US_MARKET, IN_MARKET
from .session import Session

ROOT = Path(__file__).resolve().parent.parent
STATIC = Path(__file__).resolve().parent / "static"
SETTINGS_FILE = Path(os.environ.get("TM_SETTINGS", ROOT / "settings.json"))
ACCOUNT_FILE = Path(os.environ.get("TM_ACCOUNT", ROOT / "account.json"))
SECRET_KEYS = ("polygon_api_key", "upstox_access_token", "groww_access_token", "groww_api_key", "groww_api_secret")

app = FastAPI(title="Options Time Machine")
app.mount("/static", StaticFiles(directory=STATIC), name="static")

_lock = threading.Lock()
_session: Optional[Session] = None


# ------------------------------------------------------------ persistence
def _read_json(p: Path, default):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def _write_json(p: Path, data) -> None:
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(p)


def load_settings() -> dict:
    s = _read_json(SETTINGS_FILE, {})
    # environment variables win (handy for not storing keys on disk)
    for k in SECRET_KEYS:
        if os.environ.get(k.upper()):
            s[k] = os.environ[k.upper()]
    return s


def load_account() -> dict:
    return _read_json(ACCOUNT_FILE, {"cash": None, "history": []})


def _session_or_404() -> Session:
    if _session is None:
        raise HTTPException(404, "No session. Start one first.")
    return _session


def _ready() -> Session:
    s = _session_or_404()
    if s.status != "ready":
        raise HTTPException(409, s.error or "Session still loading")
    return s


# -------------------------------------------------------------- models
class SettingsIn(BaseModel):
    values: dict


class StartIn(BaseModel):
    provider: str
    symbol: str
    date: Optional[str] = None
    capital: float = 100000
    continue_balance: bool = False
    demo_market: str = "US"
    overrides: dict = {}


class ClockIn(BaseModel):
    action: str
    value: Optional[float] = None


class OrderIn(BaseModel):
    inst: str
    side: str
    qty: int
    type: str = "MKT"
    limit: Optional[float] = None


class CancelIn(BaseModel):
    id: int


# ---------------------------------------------------------------- routes
@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/meta")
def meta():
    s = load_settings()
    acct = load_account()
    providers = []
    for key, cls in PROVIDERS.items():
        mk = cls.market
        providers.append({"key": key, "title": cls.title, "real": cls.real_data, "market": mk.code,
                          "currency": mk.currency})
    return {
        "providers": providers,
        "default_dates": {"US": previous_trading_day(US_MARKET).isoformat(),
                          "IN": previous_trading_day(IN_MARKET).isoformat()},
        "settings": {k: (bool(v) if k in SECRET_KEYS else v) for k, v in s.items()},
        "account": acct,
        "has_session": _session is not None,
    }


@app.post("/api/settings")
def save_settings(body: SettingsIn):
    s = _read_json(SETTINGS_FILE, {})
    for k, v in body.values.items():
        if k in SECRET_KEYS and (v is None or v == ""):
            continue  # blank = keep existing secret
        s[k] = v
    _write_json(SETTINGS_FILE, s)
    return {"ok": True}


@app.post("/api/start")
def start(body: StartIn):
    global _session
    settings = load_settings()
    settings["demo_market"] = body.demo_market
    try:
        provider = make_provider(body.provider, settings)
    except ProviderError as e:
        raise HTTPException(400, str(e))
    auto = not body.date
    d = date.fromisoformat(body.date) if body.date else previous_trading_day(provider.market)
    if d >= date.today() and provider.real_data:
        raise HTTPException(400, "Pick a past trading day — the time machine replays completed sessions.")
    acct = load_account()
    if body.continue_balance and acct.get("cash") is not None:
        cash = float(acct["cash"])
    else:
        if body.capital <= 0:
            raise HTTPException(400, "Starting capital must be positive")
        cash = float(body.capital)
        acct["cash"] = cash
        _write_json(ACCOUNT_FILE, acct)

    def on_settled(summary: dict):
        a = load_account()
        a["cash"] = summary["end_cash"]
        a.setdefault("history", []).append(summary)
        _write_json(ACCOUNT_FILE, a)

    with _lock:
        if _session is not None:
            _session.stop()
        _session = Session(provider, body.symbol, d, cash, auto, body.overrides)
        _session.on_settled = on_settled
    return {"ok": True}


@app.get("/api/state")
def state():
    if _session is None:
        return {"status": "none"}
    with _session.lock:
        return _session.state()


@app.post("/api/clock")
def clock(body: ClockIn):
    s = _ready()
    c = s.clock
    with s.lock:
        if body.action == "play":
            c.play()
        elif body.action == "pause":
            c.pause()
        elif body.action == "speed":
            c.set_speed(body.value or 1)
        elif body.action == "advance":
            c.advance(body.value or 60)
        elif body.action == "close":
            c.jump_to(c.end)
        else:
            raise HTTPException(400, "unknown action")
        s.tick()
    return {"ok": True}


@app.get("/api/chain")
def chain(expiry: str):
    s = _ready()
    with s.lock:
        s.request_expiry(expiry)
        return s.chain(expiry)


@app.get("/api/bars")
def bars(inst: str, since: int = 0):
    s = _ready()
    with s.lock:
        return s.series_bars(inst, since)


@app.post("/api/order")
def order(body: OrderIn):
    s = _ready()
    if s.settled:
        raise HTTPException(400, "Session is over. Start a new day.")
    if body.inst != "UND" and body.inst not in s.contracts:
        raise HTTPException(400, "Unknown instrument")
    with s.lock:
        if body.inst != "UND":
            s.enqueue(body.inst, 0)
        o = s.broker.place(body.inst, body.side, body.qty, body.type, body.limit, s.clock.now())
        s.tick()
    return {"id": o.id, "status": o.status, "note": o.note}


@app.post("/api/cancel")
def cancel(body: CancelIn):
    s = _ready()
    with s.lock:
        return {"ok": s.broker.cancel(body.id)}


@app.post("/api/account/reset")
def reset_account():
    _write_json(ACCOUNT_FILE, {"cash": None, "history": []})
    return {"ok": True}
