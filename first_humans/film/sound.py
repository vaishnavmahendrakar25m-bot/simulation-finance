#!/usr/bin/env python3
"""Synthesises the whole soundtrack from timing.json. The tune follows how Kip described Hum's song: "Hup, and then up, and then it drops."""
import json, wave, sys
from pathlib import Path
import numpy as np
SR = 44100; H = Path(__file__).parent; shots = json.loads((H / "timing.json").read_text()); TOT = shots[-1]["t0"] + shots[-1]["d"]; N = int((TOT + 1) * SR)
R = np.random.default_rng(4); amb = np.zeros((N, 2), np.float32); mus = np.zeros((N, 2), np.float32); dry = np.zeros((N, 2), np.float32)
def put(bus, t, x, g=1., pan=0.):
    i = int(t * SR); x = x[:max(0, N - i)]
    if i < 0 or not len(x): return
    if x.ndim == 1: x = np.stack([x * np.sqrt(.5 - pan / 2) * 1.41, x * np.sqrt(.5 + pan / 2) * 1.41], 1)
    bus[i:i + len(x)] += (x * g).astype(np.float32)
tt = lambda d: np.arange(int(d * SR)) / SR
def band(n, lo, hi, order=2):
    X = np.fft.rfft(R.standard_normal(n)); f = np.fft.rfftfreq(n, 1 / SR); X *= 1 / np.sqrt(1 + (np.maximum(lo, 1) / np.maximum(f, 1)) ** (2 * order)) / np.sqrt(1 + (f / hi) ** (2 * order)); x = np.fft.irfft(X, n); return x / (np.std(x) + 1e-9)
def slow(n, per, lo=.5): k = max(4, int(n / SR / per) + 3); return np.interp(np.linspace(0, k - 1, n), np.arange(k), lo + (1 - lo) * R.random(k))
def st(f): return np.stack([f(), f()], 1)
def ambience(kind, d):
    n = int(d * SR); z = np.zeros((n, 2))
    if "river" in kind: q = .5 if "night" in kind else 1; z += st(lambda: band(n, 350, 1500) * slow(n, .35, .6)) * .030 * q + st(lambda: band(n, 1800, 5200) * slow(n, .16, .2) ** 2) * .013 * q
    if kind in ("wind", "dawn", "night", "nightriver"): z += st(lambda: band(n, 90, 420) * slow(n, 1.7, .25)) * {"wind": .040, "dawn": .016, "night": .018, "nightriver": .010}[kind]
    if "night" in kind:
        t = tt(d)[:n]
        for f, p, g in ((4150, .62, .0060), (4620, .81, .0042), (3890, 1.13, .0035)): e = (np.sin(2 * np.pi * 27 * t) > 0) * ((t % p) < p * .42); e = np.convolve(e, np.ones(160) / 160, "same"); s = np.sin(2 * np.pi * f * t) * e * g; z += np.stack([s * (1 if f > 4000 else .4), s * (.5 if f > 4200 else 1)], 1)
    if kind == "dawn":
        for _ in range(int(d * .9)):
            t0 = R.random() * max(.1, d - .8); f = R.uniform(2300, 3800); x = tt(.13); c = np.sin(2 * np.pi * np.cumsum(f + R.uniform(-900, 1200) * np.sin(np.pi * x / .13)) / SR) * np.sin(np.pi * x / .13) ** 2
            for j in range(R.integers(2, 5)):
                i = int((t0 + j * .17) * SR)
                if i + len(c) < n: z[i:i + len(c), R.integers(2)] += c * .011
    if "fire" in kind or kind == "cave":
        z += st(lambda: band(n, 50, 190) * slow(n, .5, .4)) * (.022 if "fire" in kind else .012)
        if "fire" in kind:
            for _ in range(int(d * 11)):
                L = int(R.uniform(.002, .014) * SR); i = R.integers(0, n - L - 1); c = R.standard_normal(L) * np.exp(-np.linspace(0, 6, L)) * R.random() ** 3 * .22; p = R.random(); z[i:i + L, 0] += c * p; z[i:i + L, 1] += c * (1 - p)
    if kind in ("storm", "firerain"): q = 1 if kind == "storm" else .35; z += st(lambda: band(n, 900, 7000) * slow(n, .6, .7)) * .042 * q + st(lambda: band(n, 40, 200) * slow(n, 1, .3)) * .04 * q
    return z
F = .45
for s in shots:
    if s["snd"]["amb"] != "none":
        d = s["d"] + 2 * F; z = ambience(s["snd"]["amb"], d); n = len(z); k = int(2 * F * SR); env = np.ones(n); env[:k] = np.sin(np.linspace(0, np.pi / 2, k)); env[-k:] = np.cos(np.linspace(0, np.pi / 2, k)); put(amb, max(0, s["t0"] - F), z * env[:, None])
# instruments
def pluck(f, d=2.6): t = tt(d); return (np.sin(2 * np.pi * f * t) * np.exp(-t * 2.1) + .32 * np.sin(2 * np.pi * f * 2.005 * t) * np.exp(-t * 4) + .13 * np.sin(2 * np.pi * f * 5.4 * t) * np.exp(-t * 16)) * np.minimum(1, t * 350) * np.minimum(1, (d - t) * 20)
def pad(fs, d, a=1.6): t = tt(d); x = sum(np.sin(2 * np.pi * f * m * t + R.random() * 6) * g for f in fs for m, g in ((1, 1), (1.003, .7), (2.001, .22), (3, .07))) / len(fs); a = min(a, d / 2.2); return x * np.minimum(1, t / a) ** 1.5 * np.minimum(1, (d - t) / a) ** 1.5 * (.85 + .15 * np.sin(t * 1.1))
def drum(f=70, d=.7): t = tt(d); return np.sin(2 * np.pi * np.cumsum(f * (1 + 1.2 * np.exp(-t * 28))) / SR) * np.exp(-t * 7) * np.minimum(1, t * 400)
def voice(f0, f1, d, a=.09, bright=0., vib=.007, glide=.12):  # hummed note that slides in from the previous pitch
    t = tt(d); f = f1 + (f0 - f1) * np.exp(-t / max(glide, .01) * 2.2); f = f * (1 + vib * np.sin(2 * np.pi * 5.1 * t + R.random() * 6) * np.minimum(1, t / .5)); ph = 2 * np.pi * np.cumsum(f) / SR; x = 0
    for k in range(1, 15): q = k * f1; x = x + np.sin(k * ph) * (np.exp(-((q - 330) / 230) ** 2) + (.22 + bright * .8) * np.exp(-((q - 820 - 200 * bright) / 260) ** 2) + (.03 + bright * .2) * np.exp(-((q - 2500) / 500) ** 2)) / k ** .35
    x += band(len(t), 500, 2200) * .012; return x * np.minimum(1, t / a) * np.minimum(1, (d - t) / .16) * .55
D3, A3 = 146.83, 220.; nt = lambda s: D3 * 2 ** (s / 12)   # semitones above D3
HUP = [(0, 0, .42), (.45, 7, 1.0), (1.5, 9, .45), (2.0, 12, 1.15), (3.3, 9, .5), (3.85, 7, .95), (4.9, 4, .5), (5.45, 0, 1.7)]  # hup … up … and then it drops
def tune(bus, t0, k=1., oct=0, g=.14, inst="pluck", upto=99, pan=0., off=0., jit=0., bright=0., harm=None):
    prev = nt(0 + oct * 12)
    for b, s, d in HUP[:upto]:
        s2 = s if harm is None else harm.get(s, s); f = nt(s2 + oct * 12) * 2 ** ((off + R.normal(0, jit)) / 12); t = t0 + b * k + (R.normal(0, jit * .12) if jit else 0)
        put(bus, max(0, t), pluck(f) if inst == "pluck" else voice(prev, f, d * k * 1.08, bright=bright), g, pan); prev = f
for s in shots:
    t, d, m = s["t0"], s["d"], s["snd"]["mus"]; P = lambda fs, g, a=0, L=None, at=1.6: put(mus, t + a, pad([nt(x) for x in fs], (L or d - a + .8), at), g)
    if m == "title": P([-12, -5, 0], .10); tune(mus, t + 3.2, 1., 1, .10)
    elif m == "wake": P([-12, 0, 7], .05); [put(mus, t + a, pluck(nt(n)), .09, p) for a, n, p in ((1.2, 12, -.3), (3.4, 19, .3), (4.6, 16, 0), (6.8, 21, .2), (8, 24, -.2))]
    elif m == "play": tune(mus, t + .3, .62, 1, .12); tune(mus, t + 5, .62, 1, .11); [put(mus, t + a, drum(95, .25), .10) for a in np.arange(.3, d - .4, .56)]
    elif m == "humsolo": P([-12, 7], .05); tune(mus, t + .1, .5, 0, .15, "voice", 4); tune(mus, t + 6.6, .5, 0, .13, "voice", 5); tune(mus, t + 7.0, .5, 0, .07, "voice", 4, .3, harm={0: -5, 7: 4, 9: 4, 12: 7})
    elif m == "dread": P([-24, -12, -5, -4], .11)
    elif m == "love": P([-12, 0, 4, 7], .075, 0, None, 2.4); tune(mus, t + 1.2, 1.15 if d > 10 else .95, 1, .12); d > 12 and P([-7, 0, 5, 9], .07, 8.6, 6.5)
    elif m == "eclipse": P([-24, -23, -12], .17); [put(mus, t + a + b, drum(52, .5), .34 * (1 if b == 0 else .7)) for a in np.arange(1, d - 1, 1.25) for b in (0, .27)]
    elif m == "eclipse2": P([-24, -12, -11], .13, 0, 7); [put(mus, t + a + b, drum(52, .5), .24) for a in np.arange(.6, 5, 1.1) for b in (0, .25)]; P([-12, 0, 4, 7, 12], .10, 4.8); tune(mus, t + 6.8, 1.05, 1, .13)
    elif m == "storm": [put(mus, t + a, drum(60 + 20 * (i % 3 == 0), .6), .30) for i, a in enumerate(np.arange(4.8, d, .31))]; P([-24, -17], .10)
    elif m == "warm": P([-12, 0, 7, 9], .075); [put(mus, t + 1 + i * 1.5, pluck(nt(n)), .08, (-1) ** i * .3) for i, n in enumerate((12, 16, 19, 16, 21, 19, 12)[:int(d / 1.6)])]
    elif m == "humduet": P([-12, 0, 7], .06); tune(mus, t + .8, 1.2, 0, .15, "voice", pan=-.2); tune(mus, t + .86, 1.2, 0, .10, "voice", pan=.3, harm={0: -5, 7: 4, 9: 4, 12: 7, 4: 0})
    elif m == "heshwarm": P([-15, -3, 0, 4], .075); [put(mus, t + 1.5 + i * 2.1, pluck(nt(n)), .085) for i, n in enumerate((9, 12, 7, 4, 9, 0))]
    elif m == "heshwarm2": P([-7, 0, 5, 9], .08, 0, 7.2); P([-12, 0, 4, 7], .09, 6); tune(mus, t + 5, 1.1, 1, .12)
    elif m == "stars": P([-12, -5, 0, 7], .08, 0, 13, 4); P([-15, -3, 4, 9], .08, 10, 14, 4); [put(mus, t + 1.5 + i * .83, pluck(nt(36 + (0, 7, 4, 9, 2, 12)[i % 6]), 3), .022 + .012 * R.random(), R.uniform(-.8, .8)) for i in range(25)]; tune(mus, t + 21.2, 1.2, 0, .17, "voice", 3)
    elif m == "left": tune(mus, t + .9, 1.25, 0, .10, "voice", pan=.3); tune(mus, t + 9, 1.4, 0, .035, "voice", 6, .5); P([-15, -8], .09, 6)
    elif m == "grief": P([-15, -3, 0, 4], .09, 0, None, 3); [put(mus, t + 1.5 + i * 2.6, pluck(nt(n), 3.5), .075) for i, n in enumerate((12, 9, 4, -3))]
    elif m == "burial": P([-12, -5, 0], .07, 0, 12); P([-15, -3, 4], .07, 11, 12.5); tune(mus, t + 12.4, 1.3, 0, .14, "voice"); tune(mus, t + 13.4, 1.3, 0, .045, "voice", pan=.7)
    elif m == "hunger": P([-24, -15, -8], .10); [put(mus, t + a + b, drum(48, .5), .22 if b == 0 else .14) for a in np.arange(1, d - 1, 1.9) for b in (0, .34)]
    elif m == "fall": x = tt(3.4); put(mus, t + .2, np.sin(2 * np.pi * np.cumsum(2600 * 2 ** (-x * .75)) / SR) * np.sin(np.pi * x / 3.4) ** 2, .05); P([-12, -5, 4], .055, 1); tune(mus, t + 8, 1.4, 0, .07, "voice", 4)
    elif m == "last1": P([-12, 0, 4], .06); [put(mus, t + 1.2 + i * 2.7, pluck(nt(n), 3.2), .06) for i, n in enumerate((12, 7, 9, 4, 12, 7, 0)[:int(d / 2.7)])]
    elif m == "song":
        for v, (o, off, pan, g) in enumerate(((0, -.22, -.3, .11), (1, .16, .25, .075), (0, .12, -.6, .07), (1, -.12, .5, .05), (0, .3, .1, .06), (1, .25, -.1, .04))):  # eleven hungry people, "all wrong"
            for j, a in enumerate((.6, 7.6, 14.6)):
                if v < 2 + 2 * (j + 1): tune(mus, t + a + v * .05, 1., o, g * (1, 1, .75)[j], "voice", pan=pan, off=off * .8, jit=.10)
        P([-12, 0, 7], .05, 6, 17)
    elif m == "end": P([-12, -5, 0, 4], .08, 1, 19, 3); tune(mus, t + 2, 1.15, 1, .11); tune(mus, t + 13.2, 1.3, 1, .09, upto=4)
    for a, c in s["snd"].get("cue", []):
        a += t
        if c == "thunder": n = int(3.6 * SR); put(dry, a + .12, st(lambda: band(n, 28, 170, 1)) * (np.exp(-tt(3.6) * 1.1) * np.minimum(1, tt(3.6) * 60) * (.6 + .4 * slow(n, .09, 0)))[:, None], .20); put(dry, a + .05, band(int(.3 * SR), 300, 5000) * np.exp(-tt(.3) * 16), .12)
        elif "shout" in c: f = 330 if c == "shout" else 196; b = mus; [put(b, a + i * .3, voice(f * p, f * q, .34, .03, 1., 0.), .20) for i, (p, q) in enumerate(((.9, 1), (1, 1.12), (1.2, .8)))]
        elif "echo" in c: f = 330 if c != "echo3" and s["id"] == "who" else 196; q = .075 if c in ("echo", "echo3") else .035; [put(mus, a + i * .3, voice(f * p, f * r, .34, .06, .5, 0.), q, .7) for i, (p, r) in enumerate(((1, 1.12), (1.2, .8)))]
# one shared hall on the music, then level and limit
n = int(2.8 * SR); ir = np.stack([R.standard_normal(n), R.standard_normal(n)], 1) * np.exp(-tt(2.8) * 2.6)[:, None]; M = 1 << int(np.ceil(np.log2(N + n)))
wet = np.stack([np.fft.irfft(np.fft.rfft(mus[:, c], M) * np.fft.rfft(np.convolve(ir[:, c], np.ones(6) / 6, "same"), M), M)[:N] for c in (0, 1)], 1); wet *= np.std(mus) / np.std(wet) * .55
mix = amb * 1.0 + mus + wet + dry; mix *= 10 ** (-19 / 20) / np.sqrt(np.mean(mix ** 2)); mix = np.tanh(mix * 1.05) * .93
f = int(2 * SR); e = int((TOT) * SR); mix = mix[:e]; mix[-f:] *= np.linspace(1, 0, f)[:, None]; mix[:SR] *= np.linspace(0, 1, SR)[:, None]
with wave.open(sys.argv[1], "wb") as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes((mix * 32767).astype("<i2").tobytes())
db = lambda x: round(20 * np.log10(np.sqrt(np.mean(x ** 2)) + 1e-9), 1)
print("peak", round(float(np.abs(mix).max()), 3), "|", " ".join(f'{s["id"]}:{db(mix[int(s["t0"]*SR):int((s["t0"]+s["d"])*SR)])}' for s in shots))
