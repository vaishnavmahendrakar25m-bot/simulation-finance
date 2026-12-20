"""Start the Options Time Machine:  python run.py   (then open http://127.0.0.1:8765)"""
import argparse
import threading
import webbrowser

import uvicorn


def main():
    ap = argparse.ArgumentParser(description="Options Time Machine — replay yesterday's market")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    url = f"http://{args.host}:{args.port}"
    print(f"Options Time Machine running at {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()
    uvicorn.run("timemachine.server:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
