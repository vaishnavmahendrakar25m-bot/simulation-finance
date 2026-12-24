#!/usr/bin/env python3
"""First Humans: a neutral world engine for independent agents.

  world.py init                      start a run
  world.py look NAME                 what NAME perceives now
  world.py act NAME < decision.json  decide; blocks until everyone has, then shows the next moon

FH_RUN sets the run directory. All agents act simultaneously each moon.
"""
import fcntl, json, os, random, re, sys, time
from pathlib import Path

RUN = Path(os.environ.get("FH_RUN", Path(__file__).parent / "runs/run-1"))
MOONS, SEED, STALL = 14, 41, 420
FEEL = ["joy", "fear", "anger", "sadness", "love", "jealousy", "curiosity", "shame"]
PLACES = {"river": "water, fish, reeds, open to the wind", "forest": "fruit, roots, wood; dim and full of sounds",
          "plain": "herds of deer, tall grass, no cover", "cave": "dry and sheltered, no food at all",
          "ridge": "bare rock, far views, the sky close"}
ACTS = ["gather", "hunt", "rest", "explore", "tend", "comfort", "make", "feed_fire", "take_fire", "steal", "strike"]
PEOPLE = {  # joy fear anger sad love jeal curi shame
    "Ama": [4, 3, 2, 3, 7, 2, 4, 2], "Bru": [4, 2, 6, 1, 3, 5, 3, 1], "Kesh": [3, 5, 1, 3, 3, 2, 9, 2],
    "Oru": [2, 4, 2, 6, 4, 2, 5, 4], "Tali": [7, 2, 2, 1, 5, 4, 6, 1], "Dov": [3, 7, 1, 3, 5, 3, 3, 5],
    "Nim": [4, 3, 3, 2, 2, 7, 6, 2], "Sefa": [4, 5, 3, 2, 7, 2, 3, 1], "Goro": [5, 1, 4, 1, 4, 2, 2, 1],
    "Iri": [3, 3, 5, 4, 4, 3, 5, 2]}
SEASON = ["warm"] * 5 + ["cooling"] * 2 + ["cold"] * 4 + ["thaw"] * 3
RICH = {"warm": 1.0, "cooling": .7, "cold": .35, "thaw": .8}
CHILL = {"warm": 0, "cooling": 1, "cold": 3, "thaw": 1}
clip = lambda v, a=0, b=10: max(a, min(b, v))


def locked(fn):
    RUN.mkdir(parents=True, exist_ok=True)
    with open(RUN / ".lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        p = RUN / "state.json"
        s = json.loads(p.read_text()) if p.exists() else None
        r = fn(s)
        if s is not None:
            tmp = RUN / ".tmp"; tmp.write_text(json.dumps(s, indent=1)); tmp.replace(p)
        return r


def init():
    s = {"moon": 1, "since": time.time(), "pending": {}, "fires": {}, "shelter": {}, "objects": [], "child": None,
         "log": [], "people": {n: {"place": "river", "food": 3, "hunger": 3, "health": 10, "alive": True, "tools": [],
         "feel": dict(zip(FEEL, v)), "bonds": {}, "news": ["You open your eyes beside a river. Others are here. Nobody remembers anything before this."]}
         for n, v in PEOPLE.items()}}
    RUN.mkdir(parents=True, exist_ok=True)
    (RUN / "state.json").write_text(json.dumps(s, indent=1))


def view(s, n):
    p = s["people"][n]
    if not p["alive"]:
        return f"{n}, you have died. " + " ".join(p["news"]) + "\nTHE END (for you)."
    if s["moon"] > MOONS:
        return "\n".join(p["news"]) + "\nTHE END. The telling stops here."
    L = [f"=== Moon {s['moon']} · season: {SEASON[s['moon']-1]} ===", f"You are {n}, at the {p['place']} ({PLACES[p['place']]}).",
         f"Body: health {p['health']}/10, hunger {p['hunger']}/10, food carried {p['food']}, things: {', '.join(p['tools']) or 'none'}",
         "Feelings now: " + ", ".join(f"{k} {v}" for k, v in p["feel"].items()), "", "What you lived through:"]
    L += ["- " + x for x in p["news"]]
    L.append("\nWith you here:")
    for m, q in s["people"].items():
        if m != n and q["alive"] and q["place"] == p["place"]:
            top = max(q["feel"], key=q["feel"].get)
            L.append(f"- {m}: {'badly hurt or ill' if q['health'] < 4 else 'worn' if q['health'] < 7 else 'strong'}, "
                     f"{'starving' if q['hunger'] > 7 else 'hungry' if q['hunger'] > 4 else 'fed'}, carries {'much' if q['food'] > 5 else 'some' if q['food'] else 'no'} food; face shows {top}")
    if p["place"] in s["fires"]: L.append(f"- A FIRE burns here (fuel for {s['fires'][p['place']]} more moons).")
    if p["place"] in s["shelter"]: L.append("- A built shelter stands here.")
    L += [f"- Object here: {o['what']} (made by {o['by']})" for o in s["objects"] if o["place"] == p["place"]][-6:]
    c = s["child"]
    if c and c["alive"] and c["with"] == n: L.append(f"- The newborn is in your arms (child's health {c['health']}/10; it weakens if you starve).")
    return "\n".join(L)


def resolve(s):
    R, t = random.Random(SEED * 1000 + s["moon"]), s["moon"]
    P, season = s["people"], SEASON[t - 1]
    live = [n for n in P if P[n]["alive"]]
    D = {n: s["pending"].get(n) or {"do": "rest", "absent": True} for n in live}
    news, events = {n: [] for n in P}, []
    def at(pl): return [m for m in live if P[m]["place"] == pl and P[m]["alive"]]
    def tell(who, txt, skip=()):
        for m in who:
            if m not in skip: news[m].append(txt)
    def pub(kind, pl, txt, **k):
        events.append(dict(kind=kind, place=pl, text=txt, **k)); tell(at(pl), txt)
    def shock(n, **k):
        for e, v in k.items(): P[n]["feel"][e] = clip(P[n]["feel"][e] + v)
    def hurt(n, v, why):
        p = P[n]; p["health"] = clip(p["health"] - v)
        if p["health"] == 0 and p["alive"]:
            pub("death", p["place"], f"{n} died ({why}). The body does not move or answer.", who=n); p["alive"] = False
            for m in live:
                if m != n and P[m]["alive"]:
                    if P[m]["place"] != p["place"]: news[m].append(f"Word reaches you: {n} is dead ({why}).")
                    b = P[m]["bonds"].get(n, 0); shock(m, sadness=2 + max(b, 0) // 2, fear=1)
            c = s["child"]
            if c and c["alive"] and c["with"] == n:
                near = [m for m in at(p["place"]) if m != n]
                if near:
                    c["with"] = max(near, key=lambda m: P[m]["feel"]["love"]); pub("child", p["place"], f"{c['with']} takes up the newborn.")
                else: c["alive"] = False; events.append(dict(kind="death", place=p["place"], text="The newborn died, alone.", who="newborn"))
    # feelings (inertia: at most 4 points a moon), bonds, movement
    for n in live:
        d, p = D[n], P[n]
        for e in FEEL:
            try: v = round(float(d.get("feel", {}).get(e, p["feel"][e])))
            except (TypeError, ValueError): v = p["feel"][e]
            p["feel"][e] = clip(clip(v, p["feel"][e] - 4, p["feel"][e] + 4))
        for m, v in (d.get("bonds") or {}).items():
            if m in P and m != n: p["bonds"][m] = int(clip(int(v), -5, 5))
        if d.get("go") in PLACES: p["place"] = d["go"]
    for n in live:   # giving, then speech
        for m, k in (D[n].get("give") or {}).items():
            k = min(int(k), P[n]["food"])
            if m in live and m != n and k > 0 and P[m]["place"] == P[n]["place"]:
                P[n]["food"] -= k; P[m]["food"] += k; pub("give", P[n]["place"], f"{n} gave {k} food to {m}.", who=n, to=m, n=k); shock(m, love=1, joy=1)
    for n in live:
        say = str(D[n].get("say") or "")[:400]
        if say:
            to = D[n].get("to", "all"); aud = [to] if to in live and P[to]["place"] == P[n]["place"] else at(P[n]["place"])
            tell(aud, f'{n} said{" to you alone" if aud == [to] else ""}: "{say}"', [n])
    skill = lambda n: 1 - .05 * max(P[n]["feel"]["fear"] - 5, 0) - .05 * max(P[n]["feel"]["sadness"] - 5, 0)
    rich = RICH[season]
    for pl in PLACES:   # hunting is shared
        H = [n for n in at(pl) if D[n]["do"] == "hunt"]
        if H:
            if pl not in ("plain", "forest"): tell(H, "There is nothing to hunt here."); continue
            pw = sum(skill(n) + (.6 if "spear" in P[n]["tools"] else 0) + .04 * P[n]["feel"]["anger"] for n in H)
            if R.random() < min(.92, .16 * pw + .1) * (.6 + .4 * rich):
                each = max(2, round((8 + 2 * len(H)) / len(H)))
                for n in H: P[n]["food"] += each
                pub("hunt", pl, f"{', '.join(H)} brought down an animal; each hunter holds {each} food.", who=H)
            else:
                pub("hunt_fail", pl, f"{', '.join(H)} hunted and got nothing.", who=H)
                if R.random() < .3: v = R.choice(H); news[v].append("You were gored in the hunt."); hurt(v, 2, "wounds from a hunt")
    crowd = {pl: sum(D[n]["do"] == "gather" for n in at(pl)) for pl in PLACES}
    base = {"river": 4, "forest": 5, "plain": 2, "cave": 0, "ridge": 1}
    for n in R.sample(live, len(live)):
        p, d = P[n], D[n]
        if not p["alive"]: continue
        pl, a, x = p["place"], d["do"], d.get("target")
        near = x in live and x != n and P[x]["alive"] and P[x]["place"] == pl
        if a == "gather":
            g = round(base[pl] * rich * skill(n) * (1.35 if "basket" in p["tools"] else 1) / (1 + .12 * max(crowd[pl] - 2, 0)) + R.random() * 1.2)
            p["food"] += g; news[n].append(f"You gathered {g} food.")
        elif a == "rest": p["health"] = clip(p["health"] + 1); news[n].append("You rested.")
        elif a == "explore":
            f = R.choice(["a stand of bitter leaves that dulls pain", "old bones of an animal bigger than any living", "a hollow that returns your own voice", "red earth that stains the hand", "a honey nest (+3 food)", "nothing but your own footprints"])
            if "honey" in f: p["food"] += 3
            news[n].append(f"Exploring the {pl}, you found {f}."); events.append(dict(kind="explore", place=pl, text=f"{n} found {f}.", who=n))
        elif a in ("tend", "comfort") and near:
            if a == "tend": P[x]["health"] = clip(P[x]["health"] + 2)
            else:
                for e in ("fear", "sadness", "anger", "shame"): shock(x, **{e: -2})
            shock(x, love=1); shock(n, love=1); pub(a, pl, f"{n} {'tended the body of' if a == 'tend' else 'held and comforted'} {x}.", who=n, to=x)
        elif a == "make":
            w = str(d.get("what") or "something")[:140]; lw = w.lower()
            kind = next((k for k, r in dict(shelter=r"shelter|\bhut\b|\bwalls?\b|roof|windbreak|screen", basket=r"basket|\bbag\b|weav|\bnet\b|pouch", cloak=r"cloak|\bhides?\b|\bfur\b|\bskins?\b|cloth|wrap", spear=r"spear|sharp|blade|club").items() if re.search(r, lw)), "object")
            if kind != "object" and R.random() > .75 * skill(n) + .05 * p["feel"]["curiosity"]: news[n].append(f"You tried to make: {w}. It fell apart.")
            else:
                if kind == "shelter": s["shelter"][pl] = True
                elif kind != "object":
                    y = x if near else n
                    if kind not in P[y]["tools"]: P[y]["tools"].append(kind)
                if kind in ("object", "shelter"): s["objects"].append(dict(what=w, by=n, place=pl, moon=t))
                shock(n, joy=1); pub("make", pl, f"{n} made: {w}" + (f" (for {x})" if near else ""), who=n, tool=kind)
        elif a == "feed_fire":
            if pl in s["fires"]: s["fires"][pl] = min(4, s["fires"][pl] + 2); pub("fire", pl, f"{n} fed the fire.", who=n)
            else: news[n].append("There is no fire here to feed.")
        elif a == "take_fire":
            src = pl if pl in s["fires"] else None; dst = x if x in PLACES else None
            if src and dst:
                if R.random() < .75: s["fires"][dst] = 2; p["place"] = dst; pub("fire", dst, f"{n} carried living fire from the {src} to the {dst}.", who=n)
                else: news[n].append("You carried a burning branch; it died on the way, and it burned you."); hurt(n, 1, "burns")
            else: news[n].append("You could not take fire: be where a fire burns, and set target to a place.")
        elif a == "steal" and near:
            k = min(3, P[x]["food"]); P[x]["food"] -= k; p["food"] += k
            seen = [m for m in at(pl) if m not in (n,) and R.random() < .45]
            events.append(dict(kind="steal", place=pl, text=f"{n} stole {k} food from {x}.", who=n, to=x, seen=seen)); news[n].append(f"You took {k} food from {x}." + (" You felt eyes on you." if seen else " Nobody saw."))
            tell(seen, f"You SAW {n} take {k} food from {x}.")
            if x not in seen and k: news[x].append(f"{k} of your food is gone. You do not know how.")
            shock(x, anger=2)
        elif a == "strike" and near:
            v = 1 + p["feel"]["anger"] // 3 + ("spear" in p["tools"]); pub("strike", pl, f"{n} struck {x} (hurt {v}).", who=n, to=x, n=v); shock(x, fear=3, anger=3); hurt(x, v, f"struck by {n}")
        elif a in ACTS and a != "hunt": news[n].append(f"You meant to {a} {x}, but could not: they were not with you.")
    # the world's own doings
    alive = lambda: [n for n in live if P[n]["alive"]]
    if t == 3: s["fires"]["ridge"] = 3; events.append(dict(kind="world", place="ridge", text="Lightning struck the ridge and left fire burning in a dead tree.")); tell(alive(), "Light split the sky. On the ridge something bright and hot now eats a dead tree and does not stop. You have never seen this.")
    if t in (5, 9):
        prey = sorted(alive(), key=lambda n: (P[n]["place"] in s["fires"], P[n]["place"] in s["shelter"], len(at(P[n]["place"])), R.random()))
        if prey:
            v = prey[0]; pl = P[v]["place"]
            if pl in s["fires"]: pub("world", pl, "A great cat circled in the dark but would not come near the fire.")
            else:
                pub("world", pl, f"A great cat came in the dark and tore {v} before it was driven off.", who=v); [shock(m, fear=3) for m in at(pl)]; hurt(v, 5 if len(at(pl)) < 3 else 3, "a great cat")
    if t == 7 and P["Sefa"]["alive"]:
        s["child"] = {"alive": True, "health": 8, "with": "Sefa", "born": 7}; pl = P["Sefa"]["place"]; hurt("Sefa", 2, "birth")
        pub("birth", pl, "Out of Sefa's body came a new, tiny person, crying. It has no name.")
        tell([m for m in alive() if P[m]["place"] != pl], "Word reaches you: a tiny new person came out of Sefa."); [shock(m, joy=2, love=2) for m in at(pl)]
    if t == 8:
        ill = R.sample(alive(), min(3, len(alive())))
        for v in ill: news[v].append("A burning sickness is in you."); hurt(v, 3, "sickness"); shock(v, fear=2)
        events.append(dict(kind="world", place="", text=f"Sickness took hold of {', '.join(ill)}.", who=ill)); tell(alive(), f"Sick now: {', '.join(ill)}.")
    if t == 11: events.append(dict(kind="world", place="", text="A thin line of smoke rose far beyond the plain.")); tell(alive(), "Far beyond the plain a thin line of smoke rises. None of you is there.")
    # bodies
    for n in alive():
        p = P[n]; pl = p["place"]; e = min(2, p["food"]); p["food"] -= e; p["hunger"] = clip(p["hunger"] + 2 - 2 * e + (0 if e else 1))
        if p["hunger"] >= 8: news[n].append("Hunger is eating you from inside."); hurt(n, 2 if p["hunger"] == 10 else 1, "hunger")
        cold = CHILL[season] - 2 * (pl in s["fires"]) - (pl == "cave") - (pl in s["shelter"]) - ("cloak" in p["tools"])
        if P[n]["alive"] and cold > 0 and season != "thaw": news[n].append("The cold bites deep."); hurt(n, min(cold, 2) if season == "cold" else (cold if R.random() < .3 else 0), "cold")
        if P[n]["alive"] and p["hunger"] <= 3 and cold <= 0: p["health"] = clip(p["health"] + 1)
        p["food"] = p["food"] if p["food"] <= 12 else 12
    c = s["child"]
    if c and c["alive"] and c["born"] < t:
        q = P[c["with"]]; c["health"] = clip(c["health"] + (1 if q["hunger"] <= 4 else -2) - (season == "cold" and q["place"] not in s["fires"] and "cloak" not in q["tools"]))
        if not c["health"]:
            c["alive"] = False; pub("death", q["place"], "The newborn stopped breathing.", who="newborn"); tell([m for m in alive() if P[m]["place"] != q["place"]], "Word reaches you: the newborn is dead."); [shock(m, sadness=4) for m in alive()]
    for pl in list(s["fires"]):
        s["fires"][pl] -= 1
        if s["fires"][pl] <= 0: del s["fires"][pl]; pub("fire_out", pl, f"The fire at the {pl} went out.")
    s["log"].append({"moon": t, "season": season, "events": events, "decisions": D,
        "after": {n: {k: json.loads(json.dumps(P[n][k])) for k in ("place", "food", "hunger", "health", "alive", "feel", "bonds", "tools")} for n in P}, "fires": dict(s["fires"]), "child": c and dict(c)})
    for n in live: P[n]["news"] = news[n] or ["The moon passed quietly."]
    s.update(moon=t + 1, pending={}, since=time.time())


def act(n, d):
    if d.get("do") not in ACTS: return f"REJECTED: 'do' must be one of {ACTS}"
    if d.get("go") and d["go"] not in PLACES: return f"REJECTED: 'go' must be one of {list(PLACES)}"
    try:
        [int(v) for f in ("give", "bonds") for v in (d.get(f) or {}).values()]
    except (TypeError, ValueError, AttributeError): return "REJECTED: give and bonds must map names to whole numbers"
    def put(s):
        if not s["people"][n]["alive"] or s["moon"] > MOONS: return None
        if n in s["pending"]: return s["moon"]
        s["pending"][n] = d; return s["moon"]
    m = locked(put)
    while m:
        def check(s):
            if s["moon"] == m and (all(k in s["pending"] for k, p in s["people"].items() if p["alive"]) or time.time() - s["since"] > STALL): resolve(s)
            return s["moon"] > m
        if locked(check): break
        time.sleep(1)
    return locked(lambda s: view(s, n))


if __name__ == "__main__":
    c = sys.argv[1]
    if c == "init": init()
    elif c == "look": print(locked(lambda s: view(s, sys.argv[2])))
    elif c == "act":
        try: d = json.load(sys.stdin); assert isinstance(d, dict)
        except Exception as e: sys.exit(f"REJECTED: not a JSON object ({e})")
        print(act(sys.argv[2], d))
