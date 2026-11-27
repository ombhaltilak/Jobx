#!/usr/bin/env python3
"""Local Jobx dashboard: http://127.0.0.1:8765  (only reachable from this computer)

  python3 scripts/dashboard.py            # starts the server and opens the browser
  python3 scripts/dashboard.py --no-open  # start without opening a browser
  python3 scripts/dashboard.py --port 8800
"""
import csv
import gzip
import io
import json
import re
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import jobx_db as db

HERE = Path(__file__).resolve().parent
try:  # your own Gmail address, only used to build "Open in Gmail" links in your browser
    from send_mail import load_env
    MY_EMAIL = load_env()["SMTP_USER"]
except BaseException:
    MY_EMAIL = ""
PORT = 8765
IMPORT_LOCK = threading.Lock()
# application columns the Overview page uses
PAGE_FIELDS = ("id", "sent_at", "company", "position", "email", "style", "status", "followups", "followup_due",
               "last_reply_at", "last_reply_from", "last_reply_snippet", "error", "source", "reason")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else body.encode()
        zipped = len(data) > 2048 and "gzip" in (self.headers.get("Accept-Encoding") or "")
        if zipped:  # JSON shrinks about 10x; the browser unpacks it by itself
            data = gzip.compress(data, compresslevel=5)
        self.send_response(code)
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self.send(200, (HERE / "dashboard.html").read_bytes(), "text/html")
        if self.path.split("?")[0] in ("/progress", "/progress.html"):
            return self.send(200, (HERE / "progress.html").read_bytes(), "text/html")
        if self.path == "/style.css":
            return self.send(200, (HERE / "style.css").read_bytes(), "text/css")
        if self.path == "/autocomplete.js":
            return self.send(200, (HERE / "autocomplete.js").read_bytes(), "text/javascript")
        if self.path == "/api/progress":
            return self.send(200, json.dumps({**db.progress(), "me": MY_EMAIL}, default=str))
        if self.path == "/api/data":
            apps = db.list_apps()
            con = db.connect()
            rc = {r[0]: (r[1], r[2]) for r in con.execute(
                "SELECT app_id, count(*), sum(result='cleared') FROM rounds GROUP BY app_id")}
            for i, a in enumerate(apps):
                rt, rcl = rc.get(a["id"], (0, 0))
                # only the columns the page shows (no email text, notes...): keeps the download small
                apps[i] = {**{k: a[k] for k in PAGE_FIELDS}, "rounds_total": rt, "rounds_cleared": rcl,
                           "outcome": db.outcome_of(a["status"], rt)}
            review = db.list_review()
            for r in review:
                r.pop("body", None)
            return self.send(200, json.dumps({"apps": apps, "statuses": db.STATUSES,
                                              "insights": db.insights(), "review": review,
                                              "inbound": db.list_inbound(), "me": MY_EMAIL,
                                              "scheduled": db.list_scheduled(), "drafts": db.list_drafts(),
                                              "scanned_from": db.kv_get(con, "scanned_from"),
                                              "progress_suggestions": len(db.progress()["suggestions"])}, default=str))
        if self.path.startswith("/api/export.csv"):
            buf = io.StringIO()
            cols = ["id", "sent_at", "company", "position", "email", "status", "style", "followups",
                    "last_reply_at", "last_reply_from", "error", "subject", "app_dir"]
            w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
            w.writeheader()
            w.writerows(db.list_apps())
            return self.send(200, buf.getvalue(), "text/csv")
        self.send(404, '{"error":"not found"}')

    def do_POST(self):
        # custom header blocks other websites from posting here (CORS preflight is never answered)
        if self.headers.get("X-Jobx") != "1":
            return self.send(403, '{"error":"forbidden"}')
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        try:
            if self.path == "/api/status":
                db.update_status(int(body["id"]), body["status"], body.get("note") or None)
                return self.send(200, '{"ok":true}')
            if self.path == "/api/review":
                db.review_action(int(body["id"]), body["action"], body.get("company"), body.get("position"))
                return self.send(200, '{"ok":true}')
            if self.path == "/api/inbound":
                db.inbound_action(int(body["id"]), body["action"], body.get("company"), body.get("position"))
                return self.send(200, '{"ok":true}')
            if self.path == "/api/scheduled":
                sid, act = int(body["id"]), body["action"]
                import send_scheduled
                if act == "cancel":
                    send_scheduled.cancel(sid)
                elif act == "reschedule":
                    send_scheduled.reschedule(sid, body["send_at"])
                elif act == "send_now":
                    r = subprocess.run([sys.executable, str(HERE / "send_scheduled.py"), "--id", str(sid)],
                                       capture_output=True, text=True, timeout=120)
                    ok = r.returncode == 0 and "FAILED" not in r.stdout
                    return self.send(200 if ok else 500, json.dumps({"result": r.stdout.strip(), "error": r.stderr.strip()}))
                return self.send(200, '{"ok":true}')
            if self.path == "/api/outcome":
                db.set_outcome(int(body["id"]), body["outcome"], body.get("note") or None, body.get("reason"))
                return self.send(200, '{"ok":true}')
            if self.path == "/api/round":
                act = body.get("action")
                if act == "add":
                    rid = db.add_round(int(body["app_id"]), body["name"], body.get("date") or None,
                                       body.get("result") or "scheduled", body.get("notes") or None)
                    return self.send(200, json.dumps({"id": rid}))
                if act == "update":
                    db.update_round(int(body["id"]), name=body.get("name"), date=body.get("date"),
                                    result=body.get("result"), notes=body.get("notes"))
                elif act == "delete":
                    db.delete_round(int(body["id"]))
                else:
                    raise ValueError("unknown action")
                return self.send(200, '{"ok":true}')
            if self.path == "/api/suggestion":
                for i in body["ids"]:  # oldest first, so rounds come in the right order
                    db.suggestion_action(int(i), body["action"], body.get("company"), body.get("position"))
                return self.send(200, '{"ok":true}')
            if self.path == "/api/company":
                aid = db.add_company(body["company"], body["position"], body.get("email") or "",
                                     body.get("applied_at") or None, body.get("via") or "manual")
                return self.send(200, json.dumps({"id": aid}))
            if self.path == "/api/edit":
                db.edit_app(int(body["id"]), (body.get("company") or "").strip() or None,
                            (body.get("position") or "").strip() or None)
                return self.send(200, '{"ok":true}')
            if self.path == "/api/import":  # job mail from an older date range, read from Gmail
                f, t = str(body["from"])[:10], str(body["to"])[:10]
                if not (re.fullmatch(r"\d{4}-\d{2}-\d{2}", f) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", t)):
                    raise ValueError("bad dates")
                if not IMPORT_LOCK.acquire(blocking=False):
                    return self.send(409, '{"error":"An import is already running"}')
                try:
                    r = subprocess.run([sys.executable, str(HERE / "check_replies.py"), "--from", f, "--to", t],
                                       capture_output=True, text=True, timeout=900)
                finally:
                    IMPORT_LOCK.release()
                return self.send(200 if r.returncode == 0 else 500,
                                 json.dumps({"report": r.stdout, "error": r.stderr.strip()[-600:]}))
            if self.path == "/api/check":
                r = subprocess.run([sys.executable, str(HERE / "check_replies.py")], capture_output=True,
                                   text=True, timeout=300)
                return self.send(200 if r.returncode == 0 else 500,
                                 json.dumps({"report": r.stdout, "error": r.stderr.strip()}))
        except Exception as e:
            return self.send(400, json.dumps({"error": str(e)}))
        self.send(404, '{"error":"not found"}')


def main():
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else PORT
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    url = f"http://127.0.0.1:{port}"
    print(f"Jobx dashboard running at {url}  (Ctrl+C to stop)")
    if "--no-open" not in sys.argv:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
