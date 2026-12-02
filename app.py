"""Run the dashboard and its JSON API with python3 app.py."""

import argparse
import json
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from usage import clean, dashboard, parse_date

ROOT = Path(__file__).resolve().parent
ASSETS = {
    "/": ("index.html", "text/html"),
    "/styles.css": ("styles.css", "text/css"),
    "/dashboard.js": ("dashboard.js", "text/javascript"),
}


class Handler(BaseHTTPRequestHandler):
    def __init__(self, *args, dataset, **kwargs):
        self.rows, self.meta = dataset
        super().__init__(*args, **kwargs)

    def respond(self, status, content_type, body):
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, payload):
        self.respond(status, "application/json", json.dumps(payload, allow_nan=False).encode())

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/api/usage":
            self.get_usage(url.query)
        elif url.path in ASSETS:
            filename, content_type = ASSETS[url.path]
            self.respond(200, content_type, (ROOT / "static" / filename).read_bytes())
        else:
            self.send_json(404, {"error": "Page not found."})

    def get_usage(self, query_string):
        query = parse_qs(query_string)
        service = query.get("service", [""])[0].strip().casefold()
        search = query.get("q", [""])[0].strip().casefold()
        try:
            start = parse_date(query.get("start", [self.meta["start"]])[0])
            end = parse_date(query.get("end", [self.meta["end"]])[0])
        except ValueError:
            self.send_json(400, {"error": "Enter dates as YYYY-MM-DD."})
            return

        if not parse_date(self.meta["start"]) <= start <= end <= parse_date(self.meta["end"]):
            self.send_json(400, {"error": "Choose an ordered date range within the dataset."})
        elif service and service not in self.meta["services"]:
            self.send_json(400, {"error": "Choose a service from the dataset."})
        else:
            self.send_json(200, dashboard(self.rows, self.meta, start, end, service, search))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8000, type=int)
    parser.add_argument("--data", default=ROOT / "service-usage.json", type=Path)
    args = parser.parse_args()
    with args.data.open(encoding="utf-8") as source:
        dataset = clean(json.load(source))
    handler = partial(Handler, dataset=dataset)
    with ThreadingHTTPServer((args.host, args.port), handler) as server:
        print(f"Service Operations is running at http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
