#!/usr/bin/env python3
"""Jobx tracker CLI. Prints JSON. Used by the OpenCode tools, also handy by hand.

  python3 scripts/jobx.py check --company "Acme" --position "Data Analyst" --email hr@acme.com
  python3 scripts/jobx.py list [--status sent] [--since 2026-11-01] [--until 2026-11-30] [--q acme]
  python3 scripts/jobx.py update --id 3 --status interview [--note "call on Monday"]
  python3 scripts/jobx.py due
  python3 scripts/jobx.py insights
  python3 scripts/jobx.py show --id 3
  python3 scripts/jobx.py delete --id 3        # remove a test entry completely
  echo '{email json}' | python3 scripts/jobx.py schedule --at 2026-11-27T09:30
  python3 scripts/jobx.py scheduled            # pending / failed scheduled emails
  python3 scripts/jobx.py cancel --id 2        # cancel a scheduled email
  python3 scripts/jobx.py reschedule --id 2 --at 2026-11-28T10:00
  python3 scripts/jobx.py drafts               # Gmail drafts saved by Jobx, not sent yet
  python3 scripts/jobx.py outcome --id 3 --outcome selected   # waiting|in_process|selected|not_selected|withdrawn|not_relevant|other
  python3 scripts/jobx.py outcome --id 7 --outcome other --reason "Fraud / scam: asked for a fee"
  python3 scripts/jobx.py round --id 3 --name "HR round" --date 2026-12-01 [--result cleared] [--notes "..."]
  python3 scripts/jobx.py progress             # selection result and rounds for every company
  python3 scripts/jobx.py backup               # safe copy of the tracker to applications/backups/
  python3 scripts/jobx.py export               # everything that is yours in one .zip, to move to another computer
  python3 scripts/jobx.py import --file X.zip [--force]   # on the new computer (replaces its tracker; backup first)
  echo '{"instruction": "...", "lesson": "..."}' | python3 scripts/jobx.py learn
"""
import argparse
import json
import sys

import jobx_db as db


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("--company", required=True)
    c.add_argument("--position", required=True); c.add_argument("--email", default="")
    l = sub.add_parser("list")
    for f in ("status", "since", "until", "q"):
        l.add_argument(f"--{f}")
    u = sub.add_parser("update"); u.add_argument("--id", type=int, required=True)
    u.add_argument("--status", required=True); u.add_argument("--note")
    s = sub.add_parser("show"); s.add_argument("--id", type=int, required=True)
    d = sub.add_parser("delete"); d.add_argument("--id", type=int, required=True)
    sc = sub.add_parser("schedule"); sc.add_argument("--at", required=True)
    ca = sub.add_parser("cancel"); ca.add_argument("--id", type=int, required=True)
    rs = sub.add_parser("reschedule"); rs.add_argument("--id", type=int, required=True); rs.add_argument("--at", required=True)
    sub.add_parser("scheduled"); sub.add_parser("drafts"); sub.add_parser("progress"); sub.add_parser("backup")
    ex = sub.add_parser("export"); ex.add_argument("--out")
    im = sub.add_parser("import"); im.add_argument("--file", required=True); im.add_argument("--force", action="store_true")
    oc = sub.add_parser("outcome"); oc.add_argument("--id", type=int, required=True); oc.add_argument("--outcome", required=True)
    oc.add_argument("--note"); oc.add_argument("--reason", help="why not relevant / what is wrong (needed for 'other')")
    ro = sub.add_parser("round"); ro.add_argument("--id", type=int, required=True); ro.add_argument("--name", required=True)
    ro.add_argument("--date"); ro.add_argument("--result", default="scheduled"); ro.add_argument("--notes")
    sub.add_parser("due"); sub.add_parser("insights"); sub.add_parser("learn")
    a = p.parse_args()

    if a.cmd == "check":
        out = db.check_duplicate(a.company, a.position, a.email)
    elif a.cmd == "list":
        out = db.list_apps(a.status, a.since, a.until, a.q)
        for x in out:
            x.pop("body", None)
    elif a.cmd == "update":
        db.update_status(a.id, a.status, a.note)
        out = {"ok": True, "id": a.id, "status": a.status}
    elif a.cmd == "show":
        out = {"application": db.get_app(a.id), "events": db.events(a.id)}
    elif a.cmd == "delete":
        app = db.delete_app(a.id)
        out = {"deleted": a.id, "company": app["company"], "position": app["position"]}
    elif a.cmd == "schedule":
        data = json.load(sys.stdin)
        sid = db.schedule(data, a.at)
        out = {"scheduled_id": sid, "send_at": a.at, "to": data.get("to"), "subject": data.get("subject"),
               "note": "Sent by this LAPTOP at that time (or as soon as it is back on). Cancel: jobx.py cancel --id " + str(sid)}
    elif a.cmd == "scheduled":
        out = db.list_scheduled()
    elif a.cmd == "cancel":
        import send_scheduled
        out = send_scheduled.cancel(a.id)
    elif a.cmd == "reschedule":
        import send_scheduled
        out = send_scheduled.reschedule(a.id, a.at)
    elif a.cmd == "drafts":
        out = db.list_drafts()
    elif a.cmd == "outcome":
        db.set_outcome(a.id, a.outcome, a.note, a.reason)
        out = {"id": a.id, "outcome": a.outcome, **({"reason": a.reason} if a.reason else {})}
    elif a.cmd == "round":
        out = {"round_id": db.add_round(a.id, a.name, a.date, a.result, a.notes)}
    elif a.cmd == "backup":
        out = {"backup": db.backup()}
    elif a.cmd == "export":
        import transfer
        out = transfer.export(a.out)
    elif a.cmd == "import":
        import transfer
        out = transfer.import_(a.file, a.force)
    elif a.cmd == "progress":
        p = db.progress()
        out = [{"id": x["id"], "company": x["company"], "position": x["position"], "outcome": x["outcome"], **({"reason": x["reason"]} if x.get("reason") else {}),
                "rounds": [f"{r['name']} {r['date'] or ''} {r['result']}" for r in x["rounds"]]}
               for x in p["apps"] if x["outcome"] != "waiting"]
        out = {"in_process_or_decided": out, "found_in_email_not_tracked": len(p["suggestions"])}
    elif a.cmd == "due":
        out = [{k: x[k] for k in ("id", "company", "position", "email", "subject", "sent_at",
                                   "followups", "last_contact_at", "app_dir")} for x in db.due_followups()]
    elif a.cmd == "insights":
        out = db.insights()
    elif a.cmd == "learn":
        rec = json.load(sys.stdin)
        db.log_feedback({"kind": "edit", **rec})
        out = {"ok": True}
        if rec.get("lesson"):
            out["lesson_count"] = db.add_lesson(rec["lesson"])
    print(json.dumps(out, indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # clear message for the agent
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)
