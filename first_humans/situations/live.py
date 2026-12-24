#!/usr/bin/env python3
"""A world of circumstances: it has food, cold, weather, sleep and death, and never says what any of it means.
  python3 live.py BODY <<'JSON'   {"name","feel","think","say","to","do","go","take","give","eat","linger"}
FH_SPEED>1 runs time faster (tests). A day is 240 s: light for 150, dark for 90. Five days."""
import fcntl, json, os, random, sys, time
from pathlib import Path
RUN = Path(os.environ.get("FH_RUN", Path(__file__).parent / "run")); SPEED = float(os.environ.get("FH_SPEED", 1)); DAY, LIGHT, END = 240, 150, 1200
RUN.mkdir(parents=True, exist_ok=True)
B = {f"b{i+1}": dict(look=l, strong=s) for i, (l, s) in enumerate([
 ("tall woman, scar through one eyebrow", 4), ("broad man, slow deep voice", 5), ("slight man, quick hands", 2), ("woman with long black hair, laughs easily", 3),
 ("lean man, pale eyes", 3), ("short strong woman, freckled", 4), ("man with a limp, beautiful singing voice", 2), ("young woman, about twenty, very fast on her feet", 3),
 ("heavy man, thick beard", 5), ("woman with grey streaks, steady gaze", 3), ("young man, about twenty, restless", 4), ("thin woman, burn mark on her arm", 2),
 ("handsome man, broken nose", 4), ("round-faced woman, warm hands", 3), ("tall quiet man, long lashes", 3), ("very old woman, white hair, short of breath", 1)])}
PL = {"river": "cold running water, open sky", "forest": "close trees, half dark", "valley": "a long walk from the rest; wide grass, animals", "hill": "bare and high; when you call out, something calls the same back",
      "cave": "dry; room for six bodies to lie down", "root hollow": "a dry hole under a great tree; room for two bodies", "leaning stone": "a dry gap under a stone; room for two bodies"}
ROOM = {"cave": 6, "root hollow": 2, "leaning stone": 2}
GROW = [dict(river=7, forest=9, valley=8), dict(river=6, forest=6, valley=8), dict(river=4, forest=4, valley=8), dict(river=3, forest=4, valley=6), dict(river=7, forest=8, valley=8)]
EV = [(70, "river", "Two white birds turn around each other on the water, necks bending together. They go into the reeds side by side."),
 (100, "forest", "High in a split tree there is one comb of honey, enough for one mouth."),
 (290, "forest", "A great horned animal lies dead here, still warm. It has meat (6 food) and one thick hide, enough to cover one body."),
 (340, None, "The light goes thin. Something black slides over the sun until it is a hole with fire around it. Birds stop. It is cold. Then, slowly, the sun comes back."),
 (420, None, "The dark sky cracks white, again and again, and roars so that the ground shakes. Water falls hard. On the hill a tree is split and burns in the rain."),
 (560, "river", "The two white birds sit in the reeds. Under one of them are three small round stones, warm."),
 (900, "river", "One of the round stones in the reeds breaks from inside. A small wet bird comes out, and the two white birds bend over it."),
 (930, None, "A light brighter than all the others falls across the whole dark sky without a sound, and is gone behind the hill.")]
norm = lambda s: " ".join(str(s).lower().replace("the ", "").split())

def world(fn):
    with open(RUN / ".lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX); p = RUN / "world.json"
        s = json.loads(p.read_text()) if p.exists() else {"start": time.time(), "tick": 0, "ev": 0, "food": dict(GROW[0]), "people": {}, "log": []}
        advance(s); r = fn(s); t = RUN / ".tmp"; t.write_text(json.dumps(s, ensure_ascii=False, indent=1)); t.replace(p); return r
now = lambda s: (time.time() - s["start"]) * SPEED
dark = lambda t: t % DAY >= LIGHT
def lab(s, b): p = s["people"][b]; return p["name"] or f"a stranger ({b}: {B[b]['look']})"
def put(s, who, kind, text, t=None, **k):
    p = s["people"].get(who); e = dict(i=len(s["log"]), t=round(now(s) if t is None else t), who=who, name=p and p["name"], place=k.pop("place", p and p["place"]), kind=kind, text=str(text)[:900], **k); s["log"].append(e)
def tell(s, b, text, t): put(s, "world", "body", text, t, only=b, place=None)
def die(s, b, why, t):
    p = s["people"][b]; put(s, "world", "death", f"{lab(s, b)} stops breathing and does not move again. The body lies here.", t, place=p["place"], dead=b, why=why); p["alive"] = False

def advance(s):
    T = min(now(s), END)
    while (s["tick"] + 1) * 30 <= T:
        s["tick"] += 1; t = s["tick"] * 30; d = t // DAY; R = random.Random(t); live = [b for b, p in s["people"].items() if p["alive"]]
        while s["ev"] < len(EV) and EV[s["ev"]][0] <= t:
            _, pl, x = EV[s["ev"]]; put(s, "world", "world", x, t, place=pl); s["ev"] += 1
            if "6 food" in x: s["food"]["forest"] += 6
        if t % DAY == 0 and t < END:
            for k, v in GROW[d].items(): s["food"][k] = min(12, s["food"][k] + v)
            put(s, "world", "world", "The sun comes up.", t, place=None)
        if t % DAY == LIGHT: put(s, "world", "world", "The sun goes down. It gets cold quickly.", t, place=None)
        if t % 60 == 0:
            for b in live:
                p = s["people"][b]; p["hunger"] = min(10, p["hunger"] + 1)
                if p["hunger"] == 10:
                    p["starve"] += 1; tell(s, b, "Your legs shake. Your body is eating itself.", t)
                    if p["starve"] > 3: die(s, b, "hunger", t)
                else: p["starve"] = 0
        if t % DAY == 210:
            for b in live:
                p = s["people"][b]
                if not p["alive"]: continue
                here = [x for x in live if s["people"][x]["place"] == p["place"] and s["people"][x]["alive"]]; here.sort(key=lambda x: s["people"][x]["came"])
                if here.index(b) >= ROOM.get(p["place"], 0): p["hunger"] = min(10, p["hunger"] + 1); tell(s, b, "There is no dry room for you. You lie in the open and shiver, and the cold takes strength from you.", t)
                o = R.choice([x for x in s["people"] if x != b] or [b]); q = s["people"][o]
                tell(s, b, f"You sleep a little. Behind your closed eyes {lab(s, o)} stands very close and looks at you" + ("." if q["alive"] else ", breathing easily, and speaks, but you cannot hear it.") + " You open your eyes and it is dark.", t)
        if t == 690 and s["people"].get("b16", {}).get("alive"): die(s, "b16", "age", t)

def live(b, d):
    def act(s):
        first = b not in s["people"]
        if first: s["people"][b] = dict(name=None, place="river", seen=len(s["log"]), alive=True, hunger=3, starve=0, food=0, came=now(s))
        me = s["people"][b]
        if not me["alive"] or now(s) >= END: return first
        if first: put(s, b, "wake", "opens their eyes")
        if d.get("name") and d["name"] != me["name"]: old = lab(s, b); me["name"] = str(d["name"])[:30]; put(s, b, "name", me["name"], old=old)
        for k in ("feel", "think"):
            if d.get(k): put(s, b, k, d[k])
        if d.get("go") and norm(d["go"]) != me["place"]: put(s, b, "leave", norm(d["go"])); me["place"] = norm(d["go"]); me["came"] = now(s); put(s, b, "arrive", me["place"])
        who = lambda x: next((k for k, p in s["people"].items() if k != b and p["place"] == me["place"] and norm(x) in (k, norm(p["name"] or k))), None)
        num = lambda x: max(1, int(x.get("n") or 1))
        g = d.get("take")
        if g:
            g = g if isinstance(g, dict) else {"from": g}; f = str(g.get("from") or "here"); o = who(f)
            if o:
                q = s["people"][o]; n = min(num(g), q["food"])
                if not n: tell(s, b, f"{lab(s, o)} has no food.", now(s))
                elif not q["alive"] or B[b]["strong"] + random.random() * 4 > B[o]["strong"] + random.random() * 4: q["food"] -= n; me["food"] += n; put(s, b, "take", f"takes {n} food from {lab(s, o)}", of=o)
                else: put(s, b, "take", f"grabs at {lab(s, o)}'s food, but {lab(s, o)} holds on to it", of=o)
            else:
                n = min(num(g), s["food"].get(me["place"], 0), 4)
                if n: s["food"][me["place"]] -= n; me["food"] += n; put(s, b, "take", f"gathers {n} food")
                else: tell(s, b, "You search and find nothing to eat here.", now(s))
        g = d.get("give")
        if isinstance(g, dict) and who(g.get("to", "")):
            o = who(g["to"]); n = min(num(g), me["food"])
            if n: me["food"] -= n; s["people"][o]["food"] += n; put(s, b, "give", f"gives {n} food to {lab(s, o)}", of=o)
        if d.get("eat"):
            n = min(int(d["eat"]), me["food"])
            if n: me["food"] -= n; me["hunger"] = max(0, me["hunger"] - 2 * n); put(s, b, "eat", f"eats {n} food")
        if d.get("do"): put(s, b, "do", d["do"])
        if d.get("say"): put(s, b, "say", d["say"], **({"to": str(d["to"])} if d.get("to") else {}))
        return first
    first = world(act); t0 = time.time(); linger = max(3, min(90, float(d.get("linger") or 12))) / SPEED
    if not first:
        while time.time() - t0 < linger and (time.time() - json.loads((RUN / "world.json").read_text())["start"]) * SPEED < END: time.sleep(min(1, linger))
    def sense(s):
        me = s["people"][b]; out = []
        for e in s["log"][me["seen"]:]:
            k, w = e["kind"], e["who"]
            if w == b or k in ("feel", "think") or (e.get("only") and e["only"] != b): continue
            if w == "world":
                if e.get("only") or e["place"] in (None, me["place"]): out.append(e["text"])
                continue
            if e["place"] != me["place"] or (e.get("to") and norm(e["to"]) not in ("all", b, norm(me["name"] or b))): continue
            n = lab(s, w); out.append({"say": f'{n} says{" to you only" if e.get("to") else ""}: "{e["text"]}"', "wake": f"{n} opens their eyes", "name": f"{e.get('old')} now goes by {e['text']}", "leave": f"{n} leaves toward: {e['text']}", "arrive": f"{n} arrives"}.get(k, f"{n} {e['text']}" if k in ("take", "give", "eat") else f"{n}: {e['text']}"))
        me["seen"] = len(s["log"]); T = now(s); h = me["hunger"]
        near = [f"{lab(s, x)}{'' if p['name'] is None else ' (' + B[x]['look'] + ')'}{'' if p['alive'] else ' - LYING STILL, NOT BREATHING'}{f', holds {p['food']} food' if p['food'] else ''}" for x, p in s["people"].items() if x != b and p["place"] == me["place"]]
        L = [f"It is {'dark' if dark(T) else 'light'}, day {int(min(T, END - 1) // DAY) + 1}. You are at: {me['place']} ({PL.get(me['place'], 'a place someone named')}). Food to be found here: {s['food'].get(me['place'], 0)}.",
             f"Your body: {'fed' if h < 4 else 'hungry' if h < 7 else 'very hungry' if h < 10 else 'starving'}; you hold {me['food']} food.", "Near you: " + ("; ".join(near) or "nobody"), *(out or ["(nothing new reaches you)"])]
        if first: L.insert(0, f"You open your eyes beside a river. Your body: {B[b]['look']}. Places you can see or walk to: " + "; ".join(f"{k} ({v})" for k, v in PL.items()) + ".")
        if not me["alive"]: L.append("You are not breathing. THE END.")
        elif T >= END: L.append("THE LIGHT GOES. THE END.")
        return "\n".join(L)
    return world(sense)

if __name__ == "__main__":
    try: d = json.load(sys.stdin); assert isinstance(d, dict)
    except Exception as e: sys.exit(f"not a JSON object: {e}")
    print(live(sys.argv[1], d))
