"""Start the demo: `uv run python -m margin.demo` (from backend/), then open http://127.0.0.1:8000.

Options: --port N, --no-browser. Set DEMO_RUN to pick which saved eval run supplies the reviews.
"""

from __future__ import annotations

import argparse
import threading
import webbrowser


def main() -> None:
    import uvicorn

    from margin.llm.provider import load_dotenv

    parser = argparse.ArgumentParser(prog="python -m margin.demo", description="Run the Margin demo UI.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    args = parser.parse_args()
    load_dotenv()  # DEMO_RUN and, for live reviews, the provider key

    url = f"http://{args.host}:{args.port}/"
    print(f"Margin demo at {url}  (Ctrl+C to stop)")
    if not args.no_browser:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    uvicorn.run("margin.api:app", host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
