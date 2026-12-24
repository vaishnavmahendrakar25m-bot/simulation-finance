#!/usr/bin/env python3
"""Writes log.js from run/world.json, then checks that every “quote” in index.html is word for word in the record."""
import html, json, re, sys
from pathlib import Path
H = Path(__file__).parent; s = json.loads((H / "run/world.json").read_text()); P = s["people"]
nm = lambda b: P[b]["name"] or "Nose"
def fix(x): return re.sub(r"a stranger \((b\d+): [^)]*\)", lambda m: nm(m[1]), x)
out = [dict(t=e["t"], w="" if e["who"] == "world" else nm(e["who"]), p=e["place"], k=e["kind"], x=fix(e["text"]), **({"to": e["to"]} if e.get("to") else {}), **({"d": nm(e["dead"])} if e.get("dead") else {})) for e in s["log"] if e["kind"] not in ("body", "leave")]
(H / "log.js").write_text("const LOG=[\n" + ",\n".join(json.dumps(e, ensure_ascii=False) for e in out) + "\n];\n")
norm = lambda x: re.sub(r"\s+", " ", x.replace("’", "'").replace("‘", "'"))
rec = norm("\n".join(e["text"] for e in s["log"]) + (H / "PROMPT.md").read_text()); page = html.unescape((H / "index.html").read_text()).split("<script")[0]
Q = re.findall(r"“([^”]+)”", page); bad = [q for q in Q for part in norm(q).split(" … ") if part.strip(" .,") not in rec]
print(len(out), "events;", len(Q), "quotes;", "places:", sorted({e["p"] for e in out if e["p"]})); sys.exit("NOT IN RECORD: " + repr(bad) if bad else 0)
