#!/usr/bin/env python3
"""Scheduled emails.

via='gmail'  : the email waits in Gmail Drafts with a Jobx-Scheduled/<time> label and the free Google Apps
               Script (scripts/gmail_scheduler.gs) sends it, even when this laptop is off.
via='laptop' : this script sends it. A systemd timer runs it every 5 minutes (scripts/install_daily.sh);
               if the laptop was off, it goes out as soon as it is back on.

  python3 scripts/send_scheduled.py            # send laptop-scheduled emails that are due
  python3 scripts/send_scheduled.py --id 3     # send scheduled email 3 right now (either kind)
"""
import datetime as dt
import json
import subprocess
import sys

import jobx_db as db
import send_mail as sm
from send_mail import SendError, deliver, load_env


def notify(title, text):
    try:
        subprocess.run(["notify-send", "-a", "Jobx", title, text], timeout=5, check=False)
    except Exception:
        pass


def _get(con, sid):
    r = con.execute("SELECT * FROM scheduled WHERE id = ?", (sid,)).fetchone()
    if not r:
        raise ValueError(f"No scheduled email with id {sid}")
    r = dict(r)
    if r["status"] not in ("pending", "failed"):
        raise ValueError(f"Scheduled email {sid} is already {r['status']}")
    return r


def cancel(sid):
    """Cancel. A Gmail-scheduled email stays in Gmail Drafts as a normal draft (nothing is deleted)."""
    con = db.connect()
    job = _get(con, sid)
    if job["via"] == "gmail" and job["label"]:
        if not sm.set_draft_label(job["message_id"], remove=job["label"]):
            raise ValueError("The draft is no longer in Gmail Drafts; Gmail may have sent it already. "
                             "Run the inbox check to update.")
    db.cancel_scheduled(sid)
    return {"cancelled": sid, "note": "It stays in Gmail Drafts as a normal draft." if job["via"] == "gmail" else ""}


def reschedule(sid, send_at):
    con = db.connect()
    job = _get(con, sid)
    if dt.datetime.fromisoformat(send_at) < dt.datetime.now() - dt.timedelta(minutes=1):
        raise ValueError(f"{send_at} is in the past")
    if job["via"] == "gmail":
        new = sm.sched_label(send_at)
        if not sm.set_draft_label(job["message_id"], add=new, remove=job["label"]):
            raise ValueError("The draft is no longer in Gmail Drafts; Gmail may have sent it already.")
        con.execute("UPDATE scheduled SET label=? WHERE id=?", (new, sid))
        con.commit()
    db.reschedule(sid, send_at)
    return {"rescheduled": sid, "send_at": send_at}


def main():
    con = db.connect()
    if "--id" in sys.argv:
        ids = [int(sys.argv[sys.argv.index("--id") + 1])]
        due = db.rows(con.execute("SELECT * FROM scheduled WHERE id = ? AND status IN ('pending','failed')", ids))
    else:  # Gmail-scheduled ones are sent by Google, not here
        due = db.rows(con.execute("SELECT * FROM scheduled WHERE status = 'pending' AND coalesce(via,'laptop') = 'laptop' "
                                  "AND send_at <= ? ORDER BY send_at", (dt.datetime.now().isoformat(timespec="minutes"),)))
    if not due:
        print("Nothing due.")
        return
    env = load_env()
    for job in due:
        # claim it first so two runs can never send the same email twice
        if not con.execute("UPDATE scheduled SET status='sending' WHERE id=? AND status IN ('pending','failed')",
                           (job["id"],)).rowcount:
            continue
        con.commit()
        try:
            if job["via"] == "gmail":  # take it away from Google's scheduler first so it can't go out twice
                if not sm.set_draft_label(job["message_id"], remove=job["label"], env=env):
                    raise SendError("The draft is no longer in Gmail Drafts; Gmail may have sent it already.")
            result = deliver(json.loads(job["payload"]), env)
            if job["via"] == "gmail":
                sm.delete_draft(job["message_id"], env)
            con.execute("UPDATE scheduled SET status='sent', sent_at=?, result=? WHERE id=?", (db.now(), result, job["id"]))
            notify("Jobx: scheduled email sent", f"{job['company'] or ''} - {job['subject']}")
        except (SendError, Exception) as e:
            con.execute("UPDATE scheduled SET status='failed', result=? WHERE id=?", (str(e)[:500], job["id"]))
            notify("Jobx: scheduled email FAILED", f"{job['subject']}: {str(e)[:120]}")
            result = f"FAILED: {e}"
        con.commit()
        print(f"[{job['id']}] {result}")


if __name__ == "__main__":
    main()
