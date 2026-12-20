"""Black-Scholes pricing, implied volatility and greeks (European, no dividends).

Used only for DISPLAY (IV / greeks next to real traded prices) and by the
synthetic demo provider. Real-data sessions never use a model to set fills.
"""
from __future__ import annotations

import math
from typing import Optional

SQRT2 = math.sqrt(2.0)


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / SQRT2))


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)


def bs_price(S: float, K: float, T: float, r: float, sigma: float, right: str) -> float:
    intrinsic = max(S - K, 0.0) if right == "C" else max(K - S, 0.0)
    if T <= 0 or sigma <= 0 or S <= 0 or K <= 0:
        return intrinsic
    sq = sigma * math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / sq
    d2 = d1 - sq
    if right == "C":
        return S * norm_cdf(d1) - K * math.exp(-r * T) * norm_cdf(d2)
    return K * math.exp(-r * T) * norm_cdf(-d2) - S * norm_cdf(-d1)


def greeks(S: float, K: float, T: float, r: float, sigma: float, right: str) -> dict:
    if T <= 0 or sigma <= 0 or S <= 0 or K <= 0:
        itm = (S > K) if right == "C" else (S < K)
        return {"delta": (1.0 if itm else 0.0) * (1 if right == "C" else -1),
                "gamma": 0.0, "theta": 0.0, "vega": 0.0}
    sq = sigma * math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sigma * sigma) * T) / sq
    d2 = d1 - sq
    pdf = norm_pdf(d1)
    if right == "C":
        delta = norm_cdf(d1)
        theta = -S * pdf * sigma / (2 * math.sqrt(T)) - r * K * math.exp(-r * T) * norm_cdf(d2)
    else:
        delta = norm_cdf(d1) - 1.0
        theta = -S * pdf * sigma / (2 * math.sqrt(T)) + r * K * math.exp(-r * T) * norm_cdf(-d2)
    return {
        "delta": delta,
        "gamma": pdf / (S * sq),
        "theta": theta / 365.0,          # per calendar day
        "vega": S * pdf * math.sqrt(T) / 100.0,  # per 1 vol point
    }


def implied_vol(price: float, S: float, K: float, T: float, r: float, right: str) -> Optional[float]:
    """Bisection IV. Returns None when the price is outside no-arbitrage bounds."""
    if price is None or price <= 0 or T <= 0 or S <= 0 or K <= 0:
        return None
    lower = max(S - K * math.exp(-r * T), 0.0) if right == "C" else max(K * math.exp(-r * T) - S, 0.0)
    upper = S if right == "C" else K * math.exp(-r * T)
    if price <= lower + 1e-9 or price >= upper:
        return None
    lo, hi = 1e-4, 5.0
    if bs_price(S, K, T, r, hi, right) < price:
        return None
    for _ in range(80):
        mid = 0.5 * (lo + hi)
        if bs_price(S, K, T, r, mid, right) > price:
            hi = mid
        else:
            lo = mid
        if hi - lo < 1e-6:
            break
    return 0.5 * (lo + hi)
