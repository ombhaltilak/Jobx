#!/usr/bin/env python3
"""Send one job-application email (or a follow-up) over SMTP and record it in the tracker.

Usage:
  python3 scripts/send_mail.py --check      # test SMTP + IMAP login, sends nothing
  echo '{json}' | python3 scripts/send_mail.py

JSON fields:
  new application: to, cc?, subject, body, attachments?, company, position, folder?, style?,
                   options?, jd_url?, application_dir?
  follow-up:       followup_of (application id), subject, body, attachments?
  retry a failed:  retry_of (application id) + the same fields as a new application
  add --draft to save it in Gmail Drafts (with attachments) instead of sending
  add --schedule 2026-11-27T09:30 to have Gmail send it at that time (laptop can be off;
      needs the free Google Apps Script from scripts/gmail_scheduler.gs, see README)
Credentials come from .env in the project root (see .env.example).
"""
import datetime as dt
import imaplib
import json
import mimetypes
import smtplib
import ssl
import sys
import time
import unicodedata
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

import jobx_db as db

ROOT = db.ROOT


def load_env():
    env_file = ROOT / ".env"
    if not env_file.exists():
        sys.exit("ERROR: .env not found. Copy .env.example to .env and fill in SMTP_USER / SMTP_PASS.")
    env = {}
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip('"').strip("'")
    for key in ("SMTP_USER", "SMTP_PASS"):
        if not env.get(key):
            sys.exit(f"ERROR: {key} is empty in .env")
    env["SMTP_PASS"] = env["SMTP_PASS"].replace(" ", "")
    return env


def connect(env):
    host = env.get("SMTP_HOST", "smtp.gmail.com")
    port = int(env.get("SMTP_PORT", "465"))
    ctx = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, context=ctx, timeout=30)
    else:
        server = smtplib.SMTP(host, port, timeout=30)
        server.starttls(context=ctx)
    server.login(env["SMTP_USER"], env["SMTP_PASS"])
    return server


class SendError(Exception):
    pass


def build(data, env):
    """Turn the email data into a ready MIME message. Returns (msg, message_id, app_dir). Fills in data for follow-ups."""
    msg = EmailMessage()
    msg["From"] = formataddr((env.get("FROM_NAME", ""), env["SMTP_USER"]))
    message_id = make_msgid(domain=env["SMTP_USER"].split("@")[-1])

    if data.get("followup_of"):
        app = db.get_app(int(data["followup_of"]))
        if not app:
            raise SendError(f"no application with id {data['followup_of']}")
        refs = db.first_message_id(app["id"])
        data["to"] = app["email"]
        data.setdefault("cc", app.get("cc"))
        if refs:  # thread it under the original email
            msg["In-Reply-To"] = refs[-1]
            msg["References"] = " ".join(refs)
        subj = data.get("subject") or app["subject"]
        data["subject"] = subj if subj.lower().startswith("re:") else f"Re: {app['subject']}"
        app_dir = data.get("application_dir") or app.get("app_dir")
    else:
        if data.get("retry_of"):
            old = db.get_app(int(data["retry_of"])) or {}
            for k_new, k_old in (("to", "email"), ("company", "company"), ("position", "position"), ("cc", "cc")):
                data.setdefault(k_new, old.get(k_old))
        for k in ("to", "subject", "body", "company", "position"):
            if not data.get(k):
                raise SendError(f"'{k}' is required for a new application")
        app_dir = data.get("application_dir")

    for k in ("to", "cc"):  # addresses copied from LinkedIn posts are sometimes in fancy letters: 𝗶𝗻𝗳𝗼@x.com
        v = (data.get(k) or "").strip()
        plain = unicodedata.normalize("NFKC", v)
        if v and (plain != v or not v.isascii()):
            raise SendError(f"The {k} address '{v}' uses special Unicode letters (often copied from a post), so it would "
                            f"not arrive. Did you mean '{plain}'? Ask the user and use the plain address.")
        if v:
            data[k] = v
    msg["To"] = data["to"]
    if data.get("cc"):
        msg["Cc"] = data["cc"]
    msg["Subject"] = data["subject"]
    msg["Message-ID"] = message_id
    msg.set_content(data["body"])
    for p in data.get("attachments") or []:
        path = Path(p) if Path(p).is_absolute() else (ROOT / p).resolve()
        if not path.exists():
            raise SendError(f"attachment not found: {p}")
        ctype, _ = mimetypes.guess_type(path.name)
        maintype, subtype = (ctype or "application/octet-stream").split("/", 1)
        msg.add_attachment(path.read_bytes(), maintype=maintype, subtype=subtype, filename=path.name)
    return msg, message_id, app_dir


def deliver(data, env=None):
    """Send now and record it in the tracker. Returns a one-line result. Raises SendError on failure (already recorded)."""
    env = env or load_env()
    msg, message_id, app_dir = build(data, env)
    try:
        with connect(env) as server:
            refused = server.send_message(msg)
        if refused:
            raise smtplib.SMTPRecipientsRefused(refused)
    except Exception as e:
        app_id = db.record_failed(data, f"{type(e).__name__}: {e}")
        raise SendError(f"FAILED to send ({type(e).__name__}: {e}). Saved in tracker as failed"
                        + (f" (id {app_id}); retry with retry_of={app_id}." if app_id else "."))
    app_id = db.record_sent(data, message_id)
    if app_dir:
        d = (ROOT / app_dir).resolve()
        d.mkdir(parents=True, exist_ok=True)
        name = f"followup_{db.get_app(app_id)['followups']}.eml" if data.get("followup_of") else "sent.eml"
        (d / name).write_bytes(bytes(msg))
    kind = "Follow-up" if data.get("followup_of") else "Application"
    return (f"SENT. {kind} to {data['to']}" + (f" (cc {data['cc']})" if data.get("cc") else "")
            + f". Tracker id: {app_id}.")


SCHED_PARENT = "Jobx-Scheduled"   # the Apps Script sends drafts carrying a child label of this


def imap_login(env):
    M = imaplib.IMAP4_SSL(env.get("IMAP_HOST", "imap.gmail.com"), 993)
    M.login(env["SMTP_USER"], env["SMTP_PASS"])
    return M


def _box(M, flag, default):
    typ, boxes = M.list()
    for b in boxes or []:
        line = b.decode(errors="replace")
        if flag in line:
            return line.rsplit(' "/" ', 1)[-1].strip()
    return default


def _q(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def sched_label(send_at):
    """'2026-11-27T09:30' (local time) -> 'Jobx-Scheduled/2026-11-27 09.30 +0530'"""
    when = dt.datetime.fromisoformat(send_at).astimezone()
    return f"{SCHED_PARENT}/{when:%Y-%m-%d %H.%M %z}"


def gmail_scheduler_ready(M):
    """The Apps Script creates the Jobx-Scheduled label when you run its setup()."""
    typ, data = M.list('""', _q(SCHED_PARENT))
    return typ == "OK" and any(d for d in data or [])


def _append_draft(M, msg):
    drafts = _box(M, "\\Drafts", '"[Gmail]/Drafts"')
    typ, resp = M.append(drafts, r"(\Draft)", imaplib.Time2Internaldate(time.time()), bytes(msg))
    if typ != "OK":
        raise SendError(f"Gmail did not accept the draft: {resp}")
    return drafts


def _find_draft_uids(M, message_id):
    M.select(_box(M, "\\Drafts", '"[Gmail]/Drafts"'))
    typ, data = M.uid("SEARCH", None, "HEADER", "Message-ID", _q(message_id.strip()))
    return data[0].split() if typ == "OK" and data and data[0] else []


def set_draft_label(message_id, add=None, remove=None, env=None):
    """Add / remove the schedule label on a Jobx draft. Returns False if the draft is gone (sent or deleted)."""
    env = env or load_env()
    M = imap_login(env)
    try:
        if add:
            M.create(_q(add))  # fine if it already exists
        uids = _find_draft_uids(M, message_id)
        for u in uids:
            if remove:
                M.uid("STORE", u, "-X-GM-LABELS", "(" + _q(remove) + ")")
            if add:
                M.uid("STORE", u, "+X-GM-LABELS", "(" + _q(add) + ")")
        if remove:
            M.select(_box(M, "\\All", '"[Gmail]/All Mail"'))
            M.delete(_q(remove))  # empty label left behind
        return bool(uids)
    finally:
        M.logout()


def delete_draft(message_id, env=None):
    env = env or load_env()
    M = imap_login(env)
    try:
        for u in _find_draft_uids(M, message_id):
            M.uid("STORE", u, "+FLAGS", r"(\Deleted)")
        M.expunge()
    finally:
        M.logout()


def schedule_in_gmail(data, send_at, env=None):
    """Put the email in Gmail Drafts with a Jobx-Scheduled/<time> label; the Apps Script sends it at that time."""
    env = env or load_env()
    if dt.datetime.fromisoformat(send_at) < dt.datetime.now() - dt.timedelta(minutes=1):
        raise SendError(f"{send_at} is in the past")
    msg, message_id, app_dir = build(data, env)
    label = sched_label(send_at)
    M = imap_login(env)
    try:
        if not gmail_scheduler_ready(M):
            raise SendError("The Gmail scheduler is not set up yet (one time, 5 minutes, free): see README section "
                            "'Schedule with Gmail'. Until then: save it as a Gmail draft and use Gmail's own "
                            "Schedule send, or schedule it on this laptop.")
        _append_draft(M, msg)
        M.create(_q(label))
        uids = _find_draft_uids(M, message_id)
        if not uids:
            raise SendError("Draft was saved but could not be found again to label it; check Gmail Drafts.")
        for u in uids:
            M.uid("STORE", u, "+X-GM-LABELS", "(" + _q(label) + ")")
    finally:
        try:
            M.logout()
        except Exception:
            pass
    sid = db.schedule(data, send_at, via="gmail", message_id=message_id, label=label)
    if app_dir:
        d = (ROOT / app_dir).resolve()
        d.mkdir(parents=True, exist_ok=True)
        (d / "scheduled.eml").write_bytes(bytes(msg))
    names = ", ".join(Path(a).name for a in data.get("attachments") or []) or "no attachments"
    return (f"SCHEDULED IN GMAIL (id {sid}) for {send_at.replace('T', ' ')}: to {data['to']}, "
            f"\"{data['subject']}\", {names}. Google sends it within 5 minutes of that time, even if this laptop is off. "
            f"It waits in Gmail > Drafts with the label {label}.")


def save_draft(data, env=None):
    """Put the full email (with attachments) into Gmail Drafts, so you can send it from your phone or Gmail web."""
    env = env or load_env()
    msg, message_id, app_dir = build(data, env)
    M = imap_login(env)
    try:
        _append_draft(M, msg)
    finally:
        M.logout()
    draft_id = db.record_draft(data, message_id)
    if app_dir:
        d = (ROOT / app_dir).resolve()
        d.mkdir(parents=True, exist_ok=True)
        (d / "draft.eml").write_bytes(bytes(msg))
    names = ", ".join(Path(a).name for a in data.get("attachments") or []) or "no attachments"
    return (f"SAVED AS GMAIL DRAFT (draft id {draft_id}): to {data['to']}, subject \"{data['subject']}\", {names}. "
            "Open Gmail > Drafts on your phone or web to send it. Jobx will track it once it is sent.")


def main():
    if "--check" not in sys.argv and sys.stdin.isatty():
        sys.exit("This script is used by OpenCode to send emails; it waits for email data, so don't run it on its own.\n"
                 "  Test your Gmail login:   python3 scripts/send_mail.py --check\n"
                 "  Send an application:     open opencode in ~/Desktop/Jobx and type /apply")
    env = load_env()

    if "--check" in sys.argv:
        with connect(env):
            pass
        print(f"OK: SMTP login works for {env['SMTP_USER']}. Nothing was sent.")
        imap = imaplib.IMAP4_SSL(env.get("IMAP_HOST", "imap.gmail.com"), 993)
        imap.login(env["SMTP_USER"], env["SMTP_PASS"])
        imap.logout()
        print("OK: IMAP login works (daily reply check can read your inbox).")
        return

    data = json.load(sys.stdin)
    try:
        if "--schedule" in sys.argv:
            print(schedule_in_gmail(data, sys.argv[sys.argv.index("--schedule") + 1], env))
        else:
            print(save_draft(data, env) if "--draft" in sys.argv else deliver(data, env))
    except SendError as e:
        sys.exit(f"ERROR: {e}" if not str(e).startswith("FAILED") else str(e))


if __name__ == "__main__":
    main()
