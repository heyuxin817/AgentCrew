"""Read-only AgentCrew monitor. No external dependencies."""

import argparse
import socket
import threading

import json
import secrets
import time
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from dashboard import publish  # noqa: E402
import agentcrew as crew  # noqa: E402


def snapshot(home):
    db = sqlite3.connect(
        (home / "crew.sqlite").as_uri() + "?mode=ro", uri=True, timeout=1
    )
    try:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        policy = dict(db.execute("select * from policy").fetchone())
        jobs = []
        for row in db.execute("select * from jobs order by rowid desc limit 100"):
            j = dict(row)
            item = {
                k: j[k]
                for k in ("id", "agent", "goal", "state", "turn", "retries", "target")
            }
            item["events"] = [
                dict(e)
                for e in db.execute(
                    "select seq,ts,kind,body,ref from events where id=? and kind!='stdout_bytes' order by seq desc limit 80",
                    (j["id"],),
                )
            ]
            if j["artifact"]:
                try:
                    item["result"] = crew.read_verified(home, j)
                except (OSError, ValueError):
                    item["result"] = "文件缺失或校验失败，内容已隐藏"
            jobs.append(item)
    finally:
        db.close()
    return dict(jobs=jobs, tools=crew.discover(), policy=policy)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--home", required=True, type=Path)
    p.add_argument("--managed", action="store_true")
    p.add_argument("--preview", type=Path)
    p.add_argument("--watch-file", type=Path)
    a = p.parse_args()
    home = a.home.resolve()
    html = Path(__file__).with_name("monitor.html").read_text(encoding="utf8")
    data = snapshot(home)
    if a.managed:
        state_path = home / "dashboard.json"
        stop = home / "dashboard.stop"
        token = json.loads((home / "dashboard-settings.json").read_text())["token"]

        def beat(port):
            if stop.exists():
                state_path.unlink(missing_ok=True)
                raise SystemExit
            publish(state_path, dict(port=port, heartbeat=time.time()))

        for port in range(17890, 17901):
            try:
                listener = ThreadingHTTPServer(
                    ("127.0.0.1", port), BaseHTTPRequestHandler
                )
                break
            except OSError:
                continue
        else:
            listener = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        try:
            with socket.create_connection(listener.server_address, timeout=1):
                listener.get_request()[0].close()
        except OSError:
            listener.server_close()
            a.watch_file = home / "dashboard.html"
    if a.watch_file:
        path = a.watch_file.resolve()
        if path.suffix.lower() != ".html" or (
            path.exists()
            and not path.read_bytes().startswith(b"<!-- AgentCrew live -->")
        ):
            p.error("Choose a dedicated new .html path")
        print(path, flush=True)
        try:
            while True:
                raw = crew.dump(snapshot(home)).replace("<", r"\u003c")
                page = "<!-- AgentCrew live -->" + html.replace(
                    "/*live*/0", str(int(time.time() * 1000))
                ).replace("/*snapshot*/null", raw)
                tmp = path.with_name(path.name + "." + secrets.token_hex(6) + ".tmp")
                try:
                    tmp.write_text(page, encoding="utf8")
                    tmp.replace(path)
                finally:
                    tmp.unlink(missing_ok=True)
                if a.managed:
                    beat(0)
                time.sleep(3)
        except KeyboardInterrupt:
            return
    if a.preview:
        a.preview.write_text(
            html.replace("/*snapshot*/null", crew.dump(data).replace("<", r"\u003c")),
            encoding="utf8",
        )
        return
    route = "/" + (token if a.managed else secrets.token_urlsafe(24)) + "/"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("Host") != host or self.path not in (
                route,
                route + "state",
            ):
                self.send_error(404)
                return
            try:
                page = self.path == route
                body = (html if page else json.dumps(snapshot(home))).encode()
            except (sqlite3.Error, OSError, ValueError, TypeError):
                self.send_error(503)
                return
            self.send_response(200)
            self.send_header(
                "Content-Type",
                ("text/html" if page else "application/json") + "; charset=utf-8",
            )
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    if a.managed:
        with listener:
            host = f"127.0.0.1:{listener.server_port}"
            listener.RequestHandlerClass = Handler
            threading.Thread(target=listener.serve_forever, daemon=True).start()
            while True:
                beat(listener.server_port)
                time.sleep(1)
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        print("http://" + host + route, flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
