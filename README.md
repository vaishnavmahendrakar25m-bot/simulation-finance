# ⏪ Trading Time Machine

**Practise trading stocks and options on yesterday's real market, replayed minute by minute: the
same prices, the same volumes and the same option chains, as if you'd travelled one day back in
time.**

![Trading Time Machine: watchlist, option chain, order ticket and live P&L](docs/screenshot.png)
<sub>Screenshot taken in demo mode (synthetic data). With a Groww, Upstox or Polygon key, the
same screen shows real recorded market data.</sub>

---

## What it is

A paper-trading simulator that **replays a real past trading day**. By default that's the previous
session ("yesterday"). You choose:

- **which stocks and indices** to watch (e.g. `NIFTY, RELIANCE, TCS`), and
- **how much practice capital** to start with.

The clock starts at the opening bell, and the market plays back exactly as it happened. You buy
and sell stocks, buy and write options, and watch your P&L move in real time. At the closing bell
your positions are settled and the day goes into your journal.

## Why it's useful

Learning to trade is expensive when the tuition is paid in real losses, and the usual
alternatives have gaps:

| The problem | How the time machine handles it |
|---|---|
| **The market is only open 9:15–3:30 on weekdays.** If you work or study, you can't practise live. | Replay any past day **whenever you want**: evenings, weekends, holidays. |
| **Most paper-trading apps fill every order instantly**, even on strikes nobody traded. That builds false confidence. | Orders fill **only against trades that actually happened**, never above that minute's real volume. Illiquid strikes don't fill, just like in reality. |
| **A trading day is long.** Hours of nothing, then five important minutes. | Run at **1× to 300× speed**, jump ahead, or pause. Practise a whole day in 20 minutes. |
| **You get one shot at each day.** You can't test "what if I had waited?" | **Replay the same day again** with a different plan and compare the results in the journal. |
| **Backtests use hindsight.** It's easy to fool yourself with information you didn't have. | The clock **only moves forward**. You never see a price before the replay reaches it. |
| **Option pricing is hard to feel from a textbook.** | A live option chain with **IV, delta and OI** shows how premiums react minute by minute to spot moves and time decay. |

### Who it's for

- **Beginners** learning how stocks and options trade, without risking money.
- **Option traders** rehearsing expiry days, strike selection and exits on real past sessions.
- **Students** of finance who want to see derivatives pricing, liquidity and margin at work
  in a real market.

## How it works

```
 Real market data            Replay engine                  You
 (Groww / Upstox /    ──▶    clock that moves only    ──▶   watchlist, charts,
  Polygon, or demo)          forward, at your speed         option chain, orders
                                     │                             │
                                     ▼                             │
                             Paper broker  ◀───────────────────────┘
                             fills only against real traded prices and volume,
                             applies margin, charges and end-of-day settlement
```

1. **Data**: recorded 1-minute candles (price, volume, open interest) for each stock and each
   option strike, downloaded from your data provider and cached on your computer.
2. **Replay clock**: market time that runs at the speed you pick. Every screen shows only the
   minutes that have already happened.
3. **Paper broker**: turns your orders into fills using the rules in
   [*How fills work*](#how-fills-work-and-what-cant-be-replicated), and tracks cash, margin,
   charges and P&L like a real account.

## Features

- Stocks **and** options in one account: buy, sell, short-sell stocks; buy or write calls and puts.
- **Watchlist** of stocks and indices. Start with several and add more mid-replay. Indices
  (NIFTY, BANKNIFTY) are traded through their options.
- **Option chain** per symbol, with last price, volume, OI, implied volatility and delta.
- Market and limit orders, partial fills, cancel, one-click exit.
- Candlestick charts with volume for any stock or contract.
- Account panel: equity, day P&L, realized/unrealized, margin blocked, buying power, charges.
- End-of-day settlement (expiring options settle at intrinsic value) and a **journal** of every
  practice day. Your balance carries over to the next day.
- Data sources: **India** via Groww or Upstox, **US** via Polygon.io, plus an offline **demo**
  mode with synthetic data.

## Run it (on your own computer)

```bash
python3 -m venv .venv              # Windows: py -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py                      # opens http://127.0.0.1:8765
```

On a Mac the command is `python3`, not `python`. After you activate the `.venv`, plain
`python`/`pip` work. Next time you only need `source .venv/bin/activate` and `python run.py`.

Then click **⚙ Settings** and add a data key. You can also pick **Demo** in the start dialog to try
the app first.

### India (NSE): Groww

1. Historical data comes from Groww's *backtesting* API, which needs a **paid Groww Trade API
   plan**. The free plan excludes it.
2. On Groww, open Trade API → API keys. Then either:
   - generate an **access token** (valid for the day) and paste it in Settings, or
   - paste your **API key + secret**, and the app creates the daily token itself. If your key
     needs daily approval, approve it on Groww first.
3. Choose *India (NSE) — Groww*, and type `NIFTY`, `BANKNIFTY`, `FINNIFTY`, or an F&O stock like
   `RELIANCE`.

Groww keeps **expired contracts back to 2020**, so expiry days replay fully. Lot sizes come from
Groww's current instrument list. For an expired contract, the app uses the underlying's current
lot size. If NSE changed it since, set **Lot size override** in the start dialog.

### India (NSE): Upstox (free alternative)

1. Open a free Upstox account, go to the Upstox developer console, and create an app.
2. Log in through the app's OAuth flow to get an **access token**. It expires every day, so
   generate a fresh one each morning.
3. Paste it in Settings, choose *India (NSE) — Upstox*, and type `NIFTY`, `BANKNIFTY`, `FINNIFTY`,
   or an F&O stock like `RELIANCE`.

### US: Polygon.io / Massive

1. Get an API key at polygon.io. The free tier has minute bars for stocks and options from
   past days.
2. Paste it in Settings, and set **requests per minute** to what your plan allows (free = 5).
3. Choose *US market — Polygon*, and type `SPY`, `QQQ`, `AAPL`, ... (`I:SPX` for SPX if your plan
   includes indices).

> On the free tier (5 requests/min), each strike's history is one request, so the chain fills in
> gradually, nearest-to-the-money first. Everything is cached in `data_cache/`, so replaying the
> same day again is instant.

You can also set keys as environment variables: `GROWW_ACCESS_TOKEN`, `GROWW_API_KEY`,
`GROWW_API_SECRET`, `UPSTOX_ACCESS_TOKEN`, `POLYGON_API_KEY`.

## How fills work (and what can't be replicated)

| Rule | Why |
|---|---|
| An order can only trade in minutes **after** you place it | Trades already printed can't be taken back |
| **Market** order → the next minute's real opening price ± slippage (default 0.5%, min 1 tick) | Free historical data has trades, not bid/ask, so the spread is approximated |
| **Limit** order → fills only if a later minute's real low/high touches your price | Same rule as the real exchange |
| Size per minute ≤ that minute's **real volume** (adjustable participation %) | You can't buy 500 lots in a minute where 20 traded |
| Short options block margin ≈ 20% (US) / 12% (India) of spot − the out-of-the-money amount (premium received stays in cash) | Simplified. Spreads/hedges don't get a margin benefit |
| Stocks: buying uses your cash (no leverage). Short selling blocks 50% of the value as margin, and all positions close at the end of the day | Intraday-style practice. Leverage and overnight holding are not modelled yet |
| Charges: US options $0.65/contract, US stocks free. India options ₹20/order + 0.1% of sell premium; India stocks ₹20 or 0.1% per order (whichever is lower) + 0.025% on sells | Approximations, editable in code |

**Limits you should know about:**

1. **Your trades don't move the market.** It's a replay, so buying 1,000 lots won't push the price.
2. **1-minute resolution**, not tick-by-tick, and no historical order book.
3. **"Yesterday" means the previous trading day.** On Monday or a holiday you get the last session.
   You can also choose any past date in the start dialog.
4. **India expiry days (Upstox only; Groww is fine):** contracts that have expired since the
   replay date drop out of Upstox's live instrument list. The app tries Upstox's *expired instruments* API for them, which may
   need a paid Upstox plan. If that fails, a banner says so and later expiries still work.
5. Lot sizes come from the current Upstox instrument list. If NSE changed a lot size since the
   replay date, it can differ.
6. IV/greeks are Black-Scholes estimates computed from the last traded price. They are for
   reference only. Fills never use a model.

## Project layout

```
run.py                       start the local server
timemachine/
  providers/  groww.py  upstox.py  polygon.py  demo.py  base.py   data connectors (+ disk cache)
  clock.py                   replay clock (forward-only, variable speed)
  broker.py                  paper broker: fills vs real bars, volume caps, margin, fees, settlement
  session.py                 one replay day: data loading, time-gated views, option chain
  pricing.py                 Black-Scholes, implied vol, greeks
  server.py                  FastAPI endpoints
  static/                    web UI (no build step)
tests/                       pytest suite (engine + connector parsing)
```

Run the tests with `pip install pytest && pytest`.
