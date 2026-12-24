#!/usr/bin/env python3
"""A shared world with no director: it only carries words and deeds to whoever is near, and records them.

  python3 live.py BODY <<'JSON'   {"name","feel","think","say","to","do","go","linger"} - all optional
No turns, no rules, no events, no judge. Time ends FH_MINUTES after the first waking.
"""
import fcntl, json, os, random, sys, time
from pathlib import Path
RUN = Path(os.environ.get("FH_RUN", Path(__file__).parent / "run")); MIN = float(os.environ.get("FH_MINUTES", 12))
RUN.mkdir(parents=True, exist_ok=True)
norm = lambda s: " ".join(str(s).lower().replace("the ", "").split())

def world(fn):
    with open(RUN / ".lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX); p = RUN / "world.json"
        s = json.loads(p.read_text()) if p.exists() else {"start": time.time(), "people": {}, "log": []}
        r = fn(s); t = RUN / ".tmp"; t.write_text(json.dumps(s, ensure_ascii=False, indent=1)); t.replace(p); return r

def live(b, d):
    def act(s):
        first = b not in s["people"]
        me = s["people"].setdefault(b, {"name": None, "place": "river", "seen": len(s["log"])})
        if time.time() - s["start"] > MIN * 60: return first
        def put(kind, text, **k): s["log"].append(dict(i=len(s["log"]), t=round(time.time() - s["start"]), who=b, name=me["name"], place=me["place"], kind=kind, text=str(text)[:900], **k))
        if first: put("wake", "opens their eyes")
        if d.get("name") and d["name"] != me["name"]: old = me["name"]; me["name"] = str(d["name"])[:30]; put("name", me["name"], old=old)
        for k in ("feel", "think"):
            if d.get(k): put(k, d[k])
        if d.get("go") and norm(d["go"]) != me["place"]:
            put("leave", norm(d["go"])); me["place"] = norm(d["go"]); put("arrive", me["place"])
        if d.get("do"): put("do", d["do"])
        if d.get("say"): put("say", d["say"], **({"to": str(d["to"])} if d.get("to") else {}))
        return first
    first = world(act); t0 = time.time(); linger = max(3, min(90, float(d.get("linger") or 12)))
    def new(s): return [e for e in s["log"][s["people"][b]["seen"]:] if e["who"] != b and hears(s, e)]
    def hears(s, e):
        me = s["people"][b]
        if e["kind"] in ("feel", "think") or e["place"] != me["place"]: return False
        return not e.get("to") or norm(e["to"]) in (norm(me["name"] or ""), norm(b))
    while not first and time.time() - t0 < linger and time.time() - json.loads((RUN / "world.json").read_text())["start"] < MIN * 60: time.sleep(1)
    def sense(s):
        me = s["people"][b]; lab = lambda x: s["people"][x]["name"] or f"a stranger ({x})"; out = []
        for e in new(s):
            w = lab(e["who"]); k = e["kind"]
            out.append({"say": f'{w} says{" to you only" if e.get("to") else ""}: "{e["text"]}"', "do": f"{w}: {e['text']}", "wake": f"{w} opens their eyes", "name": f"{w} now goes by this name", "leave": f"{w} leaves toward: {e['text']}", "arrive": f"{w} arrives"}[k])
        me["seen"] = len(s["log"]); near = [lab(x) for x, p in s["people"].items() if x != b and p["place"] == me["place"]]
        places = sorted({p["place"] for p in s["people"].values()} | {e["place"] for e in s["log"]})
        over = time.time() - s["start"] > MIN * 60
        return "\n".join([f"You are at: {me['place']}. Near you: {', '.join(near) or 'nobody'}. Places people have been: {', '.join(places)}.", *(out or ["(nothing new reaches you)"]), *(["THE LIGHT GOES. THE END."] if over else [])])
    return world(sense)

if __name__ == "__main__":
    try: d = json.load(sys.stdin); assert isinstance(d, dict)
    except Exception as e: sys.exit(f"not a JSON object: {e}")
    print(live(sys.argv[1], d))
