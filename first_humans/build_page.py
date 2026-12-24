"""Turn a finished run into a single replay page: python3 build_page.py [run_dir]"""
import json, sys
from pathlib import Path
here = Path(__file__).parent
run = Path(sys.argv[1]) if len(sys.argv) > 1 else here / "runs/run-1"
out = []
for l in json.loads((run / "state.json").read_text())["log"]:
    live = [p for p in l["after"].values() if p["alive"]]
    out.append(dict(m=l["moon"], s=l["season"], f=l["fires"], e=[[e["kind"], e["text"]] for e in l["events"]],
        a={n: dict(place=p["place"], **({} if p["alive"] else {"dead": 1})) for n, p in l["after"].items()},
        d={n: {"do": d["do"], "t": d.get("target", ""), "w": d.get("what", "") if d["do"] == "make" else "", "say": d.get("say", ""), "th": d.get("thought", "")} for n, d in l["decisions"].items()},
        g={k: round(sum(p["feel"][k] for p in live) / len(live), 1) for k in live[0]["feel"]}))
data = json.dumps(out, ensure_ascii=False).replace("<", "\\u003c")
(run / "index.html").write_text((here / "page.template.html").read_text().replace("/*DATA*/", data))
