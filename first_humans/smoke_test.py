"""Random bots play full runs: checks the engine finishes and keeps its invariants."""
import os, random, tempfile
os.environ["FH_RUN"] = tempfile.mkdtemp()
import world as w
for seed in range(60):
    r = random.Random(seed); w.SEED = seed; w.init()
    s = w.locked(lambda s: s)
    while s["moon"] <= w.MOONS:
        for n, p in s["people"].items():
            if p["alive"]:
                s["pending"][n] = {"do": r.choice(w.ACTS + ["gather", "hunt"] * 5), "go": r.choice([*w.PLACES, "forest", "forest", "cave"]), "target": r.choice([*w.PEOPLE, *w.PLACES]),
                    "what": r.choice(["a spear", "hide cloak", "a red hand mark"]), "say": "ha", "give": {r.choice([*w.PEOPLE]): 1}, "bonds": {r.choice([*w.PEOPLE]): 9}, "feel": {"joy": r.randint(-5, 20)}}
        for n in s["people"]: w.view(s, n)
        w.resolve(s)
        for p in s["people"].values():
            assert p["food"] >= 0 and 0 <= p["health"] <= 10 and all(0 <= v <= 10 for v in p["feel"].values()); assert p["alive"] == (p["health"] > 0)
    if seed < 8: print(seed, "alive", sum(p["alive"] for p in s["people"].values()), "child", s["child"])
print("ok")
