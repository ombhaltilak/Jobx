"""Shared tracker database for Jobx (SQLite, stored in applications/jobx.db)."""
import datetime as dt
import difflib
import json
import math
import re
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "applications" / "jobx.db"
LEARN_DIR = ROOT / "learning"

STATUSES = ["sent", "followed_up", "replied", "interview", "offer",
            "rejected", "no_response", "bounced", "failed", "withdrawn",
            "not_relevant", "other"]   # not_relevant: not your field; other: fraud etc. Both keep a reason.
CLOSED_BY_YOU = ("withdrawn", "not_relevant", "other")
OPEN = ("sent", "followed_up")

FOLLOWUP_DAYS = 6        # first follow-up after this many days without reply
MAX_FOLLOWUPS = 2
NO_RESPONSE_DAYS = 30    # mark no_response after this many days with no reply

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company TEXT NOT NULL, position TEXT NOT NULL, email TEXT NOT NULL, cc TEXT,
  company_norm TEXT, position_norm TEXT,
  subject TEXT, body TEXT, word_count INTEGER,
  folder TEXT, app_dir TEXT, style TEXT, options TEXT, jd_url TEXT,
  sent_at TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'sent', status_at TEXT,
  followups INTEGER NOT NULL DEFAULT 0, last_contact_at TEXT,
  last_reply_at TEXT, last_reply_from TEXT, last_reply_snippet TEXT, notes TEXT,
  attachments TEXT, error TEXT
);
CREATE TABLE IF NOT EXISTS messages(message_id TEXT PRIMARY KEY, app_id INTEGER, kind TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, app_id INTEGER, at TEXT, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS seen(message_id TEXT PRIMARY KEY, at TEXT);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS ignored_senders(addr TEXT PRIMARY KEY, at TEXT);
-- sent mails found in Gmail (phone / web) that MAY be applications: you decide
CREATE TABLE IF NOT EXISTS review(
  id INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT UNIQUE, thread_id TEXT, sent_at TEXT,
  to_addr TEXT, subject TEXT, snippet TEXT, body TEXT, attachments TEXT,
  company TEXT, position TEXT, score INTEGER, reasons TEXT, status TEXT NOT NULL DEFAULT 'pending', app_id INTEGER
);
-- emails recruiters / portals sent you that are not replies to a tracked application
CREATE TABLE IF NOT EXISTS inbound(
  id INTEGER PRIMARY KEY AUTOINCREMENT, message_id TEXT UNIQUE, thread_id TEXT, received_at TEXT,
  from_addr TEXT, from_name TEXT, company TEXT, position TEXT, subject TEXT, snippet TEXT,
  category TEXT, score INTEGER, status TEXT NOT NULL DEFAULT 'new', app_id INTEGER
);
-- hiring rounds per application (assessment, technical, HR...), added by you or found in email
CREATE TABLE IF NOT EXISTS rounds(
  id INTEGER PRIMARY KEY AUTOINCREMENT, app_id INTEGER NOT NULL, name TEXT NOT NULL, date TEXT,
  result TEXT NOT NULL DEFAULT 'scheduled', notes TEXT, source TEXT NOT NULL DEFAULT 'manual',
  message_id TEXT UNIQUE, subject TEXT, created_at TEXT
);
-- inbox mail the scan looked at and skipped (alerts, newsletters); kept apart from 'seen' so the reply check still reads it
CREATE TABLE IF NOT EXISTS scan_skip(message_id TEXT PRIMARY KEY, at TEXT);
-- emails saved to Gmail Drafts by Jobx (tracked once you send them from Gmail)
CREATE TABLE IF NOT EXISTS drafts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, saved_at TEXT, to_addr TEXT, subject TEXT, company TEXT, position TEXT,
  kind TEXT, payload TEXT, message_id TEXT, status TEXT NOT NULL DEFAULT 'saved', app_id INTEGER
);
-- emails to be sent later: via='gmail' (Google Apps Script sends the labelled draft) or 'laptop' (send_scheduled.py)
CREATE TABLE IF NOT EXISTS scheduled(
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, send_at TEXT NOT NULL, to_addr TEXT, subject TEXT,
  company TEXT, position TEXT, kind TEXT, payload TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
  sent_at TEXT, result TEXT
);
"""
MIGRATIONS = {"applications": {"attachments": "TEXT", "error": "TEXT", "source": "TEXT DEFAULT 'jobx'", "thread_id": "TEXT",
                                   "reason": "TEXT"},  # why it is not relevant / what is wrong (fraud...)
              "scheduled": {"via": "TEXT DEFAULT 'laptop'", "message_id": "TEXT", "label": "TEXT"}}
INBOUND_CATEGORIES = {"interview": "interview", "offer": "offer", "rejection": "rejected",
                      "application_received": "sent", "outreach": "replied", "other": "replied"}


def now():
    return dt.datetime.now().isoformat(timespec="seconds")


def parse(ts):
    return dt.datetime.fromisoformat(ts) if ts else None


def days_since(ts):
    t = parse(ts)
    return (dt.datetime.now() - t).days if t else None


def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    # timeout: wait up to 15 s if another part of Jobx is writing, instead of failing with "database is locked"
    con = sqlite3.connect(DB_PATH, timeout=15)
    con.row_factory = sqlite3.Row
    # WAL: readers (dashboard) never block the writer (daily check, OpenCode) and the other way round
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(SCHEMA)
    for table, cols in MIGRATIONS.items():
        have = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        for col, typ in cols.items():
            if col not in have:
                con.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
    return con


def backup():
    """Consistent copy of the tracker, safe even while the dashboard or the daily check is running."""
    dest = DB_PATH.parent / "backups" / f"jobx-{now().replace(':', '-')}.db"
    dest.parent.mkdir(exist_ok=True)
    src, out = connect(), sqlite3.connect(dest)
    src.backup(out)
    out.close()
    return str(dest.relative_to(ROOT))


def kv_get(con, key, default=None):
    r = con.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    return r[0] if r else default


def kv_set(con, key, value):
    con.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def rows(cur):
    return [dict(r) for r in cur.fetchall()]


# ---------- name normalisation for duplicate checks ----------

_SUFFIX = re.compile(r"\b(pvt|private|ltd|limited|inc|llc|llp|corp|corporation|co|company|plc|gmbh|india)\b")
_ABBR = {"sr": "senior", "jr": "junior", "dev": "developer", "devs": "developer", "engg": "engineer",
         "eng": "engineer", "mgr": "manager", "fe": "frontend", "be": "backend", "ml": "machine learning",
         "ai": "ai", "swe": "software engineer", "sde": "software engineer"}


def norm_company(s):
    s = re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
    return " ".join(_SUFFIX.sub(" ", s).split())


def norm_position(s):
    s = re.sub(r"[^a-z0-9 ]", " ", (s or "").lower())
    s = " ".join(s.split())
    for a, b in (("front end", "frontend"), ("back end", "backend"), ("full stack", "fullstack")):
        s = s.replace(a, b)
    return " ".join(_ABBR.get(w, w) for w in s.split())


def similar(a, b, cutoff=0.85):
    return bool(a) and bool(b) and (a == b or difflib.SequenceMatcher(None, a, b).ratio() >= cutoff)


def check_duplicate(company, position, email):
    cn, pn, em = norm_company(company), norm_position(position), (email or "").strip().lower()
    con = connect()
    apps = rows(con.execute("SELECT id, company, position, email, sent_at, status, followups, "
                            "company_norm, position_norm FROM applications ORDER BY sent_at DESC"))
    same_role, other_roles, same_email = [], [], []
    for a in apps:
        same_co = similar(a["company_norm"], cn)
        same_pos = similar(a["position_norm"], pn)
        same_em = a["email"].lower() == em
        if (same_co or same_em) and same_pos:
            same_role.append(a)
        elif same_co:
            other_roles.append(a)
        elif same_em:
            same_email.append(a)
    strip = lambda L: [{k: v for k, v in a.items() if not k.endswith("_norm")} for a in L]
    ok_role = [a for a in same_role if a["status"] != "failed"]
    if same_role and not ok_role:
        verdict = "failed_before"
    else:
        verdict = None
    verdict = verdict or ("duplicate" if same_role else "same_company_other_role" if other_roles
               else "same_recruiter_other_company" if same_email else "new")
    msg = {
        "duplicate": "You already applied to this company for this same position.",
        "same_company_other_role": "You applied to this company before, but for a different position. OK to apply.",
        "same_recruiter_other_company": "You emailed this address before for a different company (maybe a recruiter/agency).",
        "failed_before": "You tried this company + position before but the email FAILED to send. Retry it (retry_of id) instead of creating a new one.",
        "new": "No earlier application found for this company + position + email.",
    }[verdict]
    pending = []
    for table, label, when in (("scheduled", "scheduled for", "send_at"), ("drafts", "Gmail draft saved", "saved_at")):
        status = "pending" if table == "scheduled" else "saved"
        for r in rows(con.execute(f"SELECT * FROM {table} WHERE status = ?", (status,))):
            if (similar(norm_company(r["company"]), cn) or (r["to_addr"] or "").lower() == em) and \
                    similar(norm_position(r["position"]), pn):
                pending.append(f"{label} {r[when][:16]} (id {r['id']}): {r['subject']}")
    if pending and verdict in ("new", "same_company_other_role", "same_recruiter_other_company"):
        verdict, msg = "pending", "This job is already scheduled or saved as a Gmail draft: " + "; ".join(pending)
    return {"verdict": verdict, "message": msg, "pending_drafts_or_scheduled": pending, "same_position": strip(same_role),
            "same_company_other_positions": strip(other_roles), "same_email_other_company": strip(same_email)}


# ---------- writes ----------

def add_event(con, app_id, kind, detail=""):
    con.execute("INSERT INTO events(app_id, at, kind, detail) VALUES (?,?,?,?)", (app_id, now(), kind, detail))


def record_sent(data, message_id, ts=None):
    """Store a newly sent application or a follow-up. Returns the application id."""
    con = connect()
    ts = ts or now()
    if data.get("followup_of"):
        app_id = int(data["followup_of"])
        con.execute("UPDATE applications SET followups = followups + 1, last_contact_at = ?, "
                    "status = CASE WHEN status IN ('sent','followed_up','no_response') THEN 'followed_up' ELSE status END, "
                    "status_at = ? WHERE id = ?", (ts, ts, app_id))
        con.execute("INSERT OR IGNORE INTO messages VALUES (?,?,?,?)", (message_id, app_id, "followup", ts))
        add_event(con, app_id, "followup_sent", data["subject"])
    elif data.get("retry_of"):
        app_id = int(data["retry_of"])
        body = data.get("body", "")
        con.execute("UPDATE applications SET status='sent', status_at=?, sent_at=?, last_contact_at=?, error=NULL, "
                    "subject=?, body=?, word_count=?, attachments=? WHERE id=?",
                    (ts, ts, ts, data["subject"], body, len(body.split()),
                     json.dumps(data.get("attachments") or []), app_id))
        con.execute("INSERT OR IGNORE INTO messages VALUES (?,?,?,?)", (message_id, app_id, "original", ts))
        add_event(con, app_id, "sent", "retry: " + data["subject"])
    else:
        body = data.get("body", "")
        cur = con.execute(
            "INSERT INTO applications(company, position, email, cc, company_norm, position_norm, subject, body, "
            "word_count, folder, app_dir, style, options, jd_url, sent_at, status, status_at, last_contact_at, attachments) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (data["company"], data["position"], data["to"], data.get("cc"),
             norm_company(data["company"]), norm_position(data["position"]),
             data["subject"], body, len(body.split()), data.get("folder"), data.get("application_dir"),
             (data.get("style") or "").lower() or None, json.dumps(data.get("options") or []),
             data.get("jd_url"), ts, "sent", ts, ts, json.dumps(data.get("attachments") or [])))
        app_id = cur.lastrowid
        con.execute("INSERT OR IGNORE INTO messages VALUES (?,?,?,?)", (message_id, app_id, "original", ts))
        add_event(con, app_id, "sent", data["subject"])
    con.commit()
    return app_id


def _kind(data):
    return "followup" if data.get("followup_of") else "retry" if data.get("retry_of") else "application"


def _company_position(data):
    if data.get("followup_of"):
        a = get_app(int(data["followup_of"])) or {}
        return a.get("company"), a.get("position")
    return data.get("company"), data.get("position")


def record_draft(data, message_id):
    con = connect()
    company, position = _company_position(data)
    cur = con.execute("INSERT INTO drafts(saved_at, to_addr, subject, company, position, kind, payload, message_id) "
                      "VALUES (?,?,?,?,?,?,?,?)", (now(), data["to"], data["subject"], company, position, _kind(data),
                                                   json.dumps(data), message_id))
    if data.get("followup_of"):
        add_event(con, int(data["followup_of"]), "draft_saved", data["subject"])
    con.commit()
    return cur.lastrowid


def match_draft(con, to_addr, subject):
    """A mail found in Gmail Sent that was a Jobx draft, or a Jobx email Gmail sent on schedule?
    Match on recipient + subject. Returns the row with 'table' set to 'drafts' or 'scheduled'."""
    subject = re.sub(r"\s+", " ", subject or "").strip()
    for table, cond in (("scheduled", "status='pending' AND via='gmail'"), ("drafts", "status='saved'")):
        for r in con.execute(f"SELECT * FROM {table} WHERE {cond} AND lower(to_addr)=lower(?)", (to_addr,)):
            if re.sub(r"\s+", " ", r["subject"] or "").strip() == subject:
                return {**dict(r), "table": table}
    return None


def schedule(data, send_at, via="laptop", message_id=None, label=None):
    """Queue an email. send_at: local time 'YYYY-MM-DDTHH:MM'. Returns the schedule id."""
    when = dt.datetime.fromisoformat(send_at)
    if when < dt.datetime.now() - dt.timedelta(minutes=1):
        raise ValueError(f"{send_at} is in the past")
    con = connect()
    company, position = _company_position(data)
    to = data.get("to") or (get_app(int(data["followup_of"])) or {}).get("email")
    cur = con.execute("INSERT INTO scheduled(created_at, send_at, to_addr, subject, company, position, kind, payload, "
                      "via, message_id, label) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (now(), when.isoformat(timespec="minutes"), to, data.get("subject"), company, position,
                       _kind(data), json.dumps(data), via, message_id, label))
    if data.get("followup_of"):
        add_event(con, int(data["followup_of"]), "followup_scheduled", f"{send_at}: {data.get('subject')}")
    con.commit()
    return cur.lastrowid


def list_scheduled(statuses=("pending", "sending", "failed")):
    q = ",".join("?" * len(statuses))
    out = rows(connect().execute(f"SELECT * FROM scheduled WHERE status IN ({q}) ORDER BY send_at", statuses))
    for r in out:
        r["attachments"] = json.loads(r["payload"]).get("attachments") or []
        r.pop("payload", None)
    return out


def list_drafts(status="saved"):
    out = rows(connect().execute("SELECT * FROM drafts WHERE status = ? ORDER BY saved_at DESC", (status,)))
    for r in out:
        r["attachments"] = json.loads(r["payload"]).get("attachments") or []
        r.pop("payload", None)
    return out


def cancel_scheduled(sid):
    con = connect()
    n = con.execute("UPDATE scheduled SET status='cancelled' WHERE id=? AND status IN ('pending','failed')", (sid,)).rowcount
    con.commit()
    if not n:
        raise ValueError(f"Scheduled email {sid} is not pending (already sent or cancelled?)")


def reschedule(sid, send_at):
    con = connect()
    when = dt.datetime.fromisoformat(send_at)
    n = con.execute("UPDATE scheduled SET send_at=?, status='pending', result=NULL WHERE id=? AND status IN ('pending','failed')",
                    (when.isoformat(timespec="minutes"), sid)).rowcount
    con.commit()
    if not n:
        raise ValueError(f"Scheduled email {sid} can't be changed")


def record_failed(data, error):
    """A send that failed. New applications get a row with status 'failed' so you can retry later."""
    con = connect()
    ts = now()
    error = str(error)[:500]
    app_id = data.get("followup_of") or data.get("retry_of")
    if app_id:
        app_id = int(app_id)
        add_event(con, app_id, "send_failed", error)
        if data.get("retry_of"):
            con.execute("UPDATE applications SET error=?, status_at=? WHERE id=?", (error, ts, app_id))
    elif data.get("company") and data.get("position") and data.get("to"):
        body = data.get("body", "")
        cur = con.execute(
            "INSERT INTO applications(company, position, email, cc, company_norm, position_norm, subject, body, "
            "word_count, folder, app_dir, style, options, jd_url, sent_at, status, status_at, attachments, error) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (data["company"], data["position"], data["to"], data.get("cc"),
             norm_company(data["company"]), norm_position(data["position"]),
             data.get("subject"), body, len(body.split()), data.get("folder"), data.get("application_dir"),
             (data.get("style") or "").lower() or None, json.dumps(data.get("options") or []),
             data.get("jd_url"), ts, "failed", ts, json.dumps(data.get("attachments") or []), error))
        app_id = cur.lastrowid
        add_event(con, app_id, "send_failed", error)
    con.commit()
    return app_id


def _same_job(con, company, position):
    cn, pn = norm_company(company), norm_position(position)
    if not cn or cn.startswith("unknown") or not pn or pn.startswith("unknown"):
        return None
    for r in con.execute("SELECT * FROM applications WHERE status NOT IN ('failed','bounced') ORDER BY sent_at"):
        if similar(r["company_norm"], cn) and similar(r["position_norm"], pn):
            return dict(r)
    return None


def add_application_row(con, *, company, position, email, subject, body, sent_at, status, source,
                        message_id=None, thread_id=None, attachments=None, note=None):
    """Insert an application that did not go through send_mail.py (phone/web, portal, recruiter).
    If you already applied to the same company + position, this email counts as a follow-up of that one."""
    same = _same_job(con, company, position)
    if same and source == "phone/web":
        first = min(same["sent_at"], sent_at)
        con.execute("UPDATE applications SET followups = followups + 1, sent_at = ?, "
                    "last_contact_at = max(coalesce(last_contact_at, ''), ?), "
                    "status = CASE WHEN status IN ('sent','no_response') THEN 'followed_up' ELSE status END, status_at = ? "
                    "WHERE id = ?", (first, sent_at, now(), same["id"]))
        if message_id:
            con.execute("INSERT OR IGNORE INTO messages VALUES (?,?,?,?)", (message_id, same["id"], "followup", sent_at))
        add_event(con, same["id"], "followup_imported", f"{source}: {subject} (to {email})")
        return same["id"]
    cur = con.execute(
        "INSERT INTO applications(company, position, email, company_norm, position_norm, subject, body, word_count, "
        "sent_at, status, status_at, last_contact_at, attachments, source, thread_id, notes) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (company, position, email, norm_company(company), norm_position(position), subject, body,
         len((body or "").split()), sent_at, status, now(), sent_at, json.dumps(attachments or []), source, thread_id,
         f"{now()[:10]}: {note}" if note else None))
    app_id = cur.lastrowid
    if message_id:
        con.execute("INSERT OR IGNORE INTO messages VALUES (?,?,?,?)", (message_id, app_id, "original", sent_at))
    add_event(con, app_id, "imported", f"{source}: {subject}")
    return app_id


def review_action(review_id, action, company=None, position=None):
    """action: add (track it as an application) | ignore (not a job email)."""
    con = connect()
    r = con.execute("SELECT * FROM review WHERE id = ?", (review_id,)).fetchone()
    if not r:
        raise ValueError(f"No review item {review_id}")
    r = dict(r)
    if action == "add":
        app_id = add_application_row(
            con, company=(company or r["company"] or "Unknown company").strip(),
            position=(position or r["position"] or "Unknown position").strip(), email=r["to_addr"],
            subject=r["subject"], body=r["body"], sent_at=r["sent_at"], status="sent", source="phone/web",
            message_id=r["message_id"], thread_id=r["thread_id"], attachments=json.loads(r["attachments"] or "[]"))
        if "fancy Unicode letters" in (r["reasons"] or ""):
            con.execute("UPDATE applications SET error=? WHERE id=?",
                        (r["reasons"][r["reasons"].index("the address was typed"):], app_id))
        con.execute("UPDATE review SET status='added', app_id=?, company=?, position=? WHERE id=?",
                    (app_id, company or r["company"], position or r["position"], review_id))
    elif action == "ignore":
        con.execute("UPDATE review SET status='ignored' WHERE id=?", (review_id,))
    else:
        raise ValueError("action must be add or ignore")
    con.commit()


def inbound_action(inbound_id, action, company=None, position=None):
    """action: done | new | ignore | ignore_sender | track (start tracking as an application)."""
    con = connect()
    r = con.execute("SELECT * FROM inbound WHERE id = ?", (inbound_id,)).fetchone()
    if not r:
        raise ValueError(f"No recruiter email {inbound_id}")
    r = dict(r)
    if action in ("done", "new", "ignore"):
        con.execute("UPDATE inbound SET status=? WHERE id=?", ({"ignore": "ignored"}.get(action, action), inbound_id))
    elif action == "ignore_sender":
        con.execute("INSERT OR IGNORE INTO ignored_senders VALUES (?,?)", (r["from_addr"].lower(), now()))
        con.execute("UPDATE inbound SET status='ignored' WHERE from_addr = ? COLLATE NOCASE", (r["from_addr"],))
    elif action == "track":
        app_id = track_inbound(con, r, company, position)
        con.commit()
        return app_id
    else:
        raise ValueError("unknown action")
    con.commit()


def track_inbound(con, r, company=None, position=None, note=None):
    """Start tracking a recruiter / job-site email as an application (no commit). Returns the application id.
    An email about a job you already track is linked to it instead of making a duplicate."""
    company = (company or r["company"] or "Unknown company").strip()
    position = (position or r["position"] or "").strip()
    old = find_app_for_company(con, company, position)
    if old and (not position or old["position"] == "Unknown position"
                or similar(old["position_norm"], norm_position(position), 0.7)):
        # same job you already track (a reminder, or a second email from the job site): link it, don't duplicate
        link_inbound(con, old["id"], r, position)
        return old["id"]
    status = INBOUND_CATEGORIES.get(r["category"], "replied")
    app_id = add_application_row(
        con, company=company, position=position or "Unknown position", email=r["from_addr"],
        subject=r["subject"], body="", sent_at=r["received_at"], status=status,
        source="recruiter" if r["category"] == "outreach" else "portal",
        message_id=r["message_id"], thread_id=r["thread_id"],
        note=note or f"from recruiter email: {r['category']}")
    con.execute("UPDATE applications SET last_reply_at=?, last_reply_from=?, last_reply_snippet=? WHERE id=?",
                (r["received_at"], r["from_addr"], r["snippet"], app_id))
    con.execute("UPDATE inbound SET status='tracked', app_id=? WHERE id=?", (app_id, r["id"]))
    if r["category"] in PROGRESS_CATEGORIES:
        apply_mail_event(con, app_id, r["category"], r["subject"], r["snippet"], r["received_at"], r["message_id"],
                         set_status=False)
    return app_id


# a subject that clearly says "you applied" (not a reminder, a nudge to finish, or an ad)
CONFIRM_SUBJECT = re.compile(
    r"your application was sent to|thanks?( you)? for (applying|your application)|application (has been |was )?(received|submitted)|"
    r"received your application|your application (to|for) .{3,90}?\b(at|with)\b|\bcv submitted|successfully applied", re.I)
NOT_CONFIRM = re.compile(r"closing soon|don.?t forget|complete your application|reminder|verify|assessment|is hiring|"
                         r"update on your application|next step|a little something|interview", re.I)
NOT_A_COMPANY = {"india", "invalidemail", "linkedin", "naukri", "unstop", "indeed", "workday", "greenhouse", "lever"}


def _plausible_company(c):
    return (c and len(c) <= 50 and "\n" not in c and "\r" not in c and not c.lower().startswith("unknown")
            and c.lower() not in NOT_A_COMPANY and not re.search(r"\bR\d{5,}|\s-\s", c))


def auto_track_confirmations(con):
    """Job sites confirm applications you made on their website ("Your application was sent to Acme",
    "Thank you for applying"). Track those by themselves, so nothing depends on a click that is lost
    when the tracker is rebuilt. Only clear cases: a new confirmation naming both the company and the job.
    Returns [(company, position)] of new applications (no commit)."""
    out = []
    for r in con.execute("SELECT * FROM inbound WHERE status='new' AND app_id IS NULL AND category='application_received' "
                         "ORDER BY received_at").fetchall():
        r = dict(r)
        company, position = (r["company"] or "").strip(), (r["position"] or "").strip()
        subject = r["subject"] or ""
        if not (_plausible_company(company) and position and CONFIRM_SUBJECT.search(subject)
                and not NOT_CONFIRM.search(subject)):
            continue  # anything unclear stays in Recruiter emails for you to decide
        before = con.execute("SELECT max(id) FROM applications").fetchone()[0] or 0
        app_id = track_inbound(con, r, note="confirmation from the job site, tracked automatically")
        if app_id > before:
            out.append((company, position))
    return out


def link_inbound(con, app_id, r, position=None):
    """Attach a recruiter email to an application you already track."""
    app = dict(con.execute("SELECT * FROM applications WHERE id=?", (app_id,)).fetchone())
    if position and app["position"] == "Unknown position":
        con.execute("UPDATE applications SET position=?, position_norm=? WHERE id=?", (position, norm_position(position), app_id))
    if (r["received_at"] or "") > (app["last_reply_at"] or ""):
        con.execute("UPDATE applications SET last_reply_at=?, last_reply_from=?, last_reply_snippet=? WHERE id=?",
                    (r["received_at"], r["from_addr"], r["snippet"], app_id))
    con.execute("UPDATE inbound SET status='tracked', app_id=? WHERE id=?", (app_id, r["id"]))
    add_event(con, app_id, "email_linked", f"{r['category']}: {r['subject'][:120]}")
    if r["category"] in PROGRESS_CATEGORIES:
        apply_mail_event(con, app_id, r["category"], r["subject"], r["snippet"], r["received_at"], r["message_id"],
                         set_status=False)


def merge_apps(keep_id, other_ids):
    """Fold duplicate applications into one: their emails, history and rounds move to keep_id."""
    con = connect()
    for oid in other_ids:
        for table in ("events", "messages", "rounds", "inbound"):
            con.execute(f"UPDATE OR IGNORE {table} SET app_id=? WHERE app_id=?", (keep_id, oid))
        for table in ("events", "messages", "rounds"):
            con.execute(f"DELETE FROM {table} WHERE app_id=?", (oid,))
        con.execute("DELETE FROM applications WHERE id=?", (oid,))
    add_event(con, keep_id, "merged", f"merged duplicates {', '.join(map(str, other_ids))}")
    con.commit()


def edit_app(app_id, company=None, position=None):
    con = connect()
    if company:
        con.execute("UPDATE applications SET company=?, company_norm=? WHERE id=?", (company, norm_company(company), app_id))
    if position:
        con.execute("UPDATE applications SET position=?, position_norm=? WHERE id=?", (position, norm_position(position), app_id))
    add_event(con, app_id, "edited", f"{company or ''} / {position or ''}")
    con.commit()


def list_review(status="pending"):
    return rows(connect().execute("SELECT * FROM review WHERE status = ? ORDER BY sent_at DESC", (status,)))


def list_inbound(statuses=("new", "done", "tracked")):
    q = ",".join("?" * len(statuses))
    return rows(connect().execute(f"SELECT * FROM inbound WHERE status IN ({q}) ORDER BY received_at DESC", statuses))


def get_app(app_id):
    r = connect().execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
    return dict(r) if r else None


def first_message_id(app_id):
    r = connect().execute("SELECT message_id FROM messages WHERE app_id = ? ORDER BY at", (app_id,)).fetchall()
    return [x["message_id"] for x in r]


def update_status(app_id, status, note=None):
    if status not in STATUSES:
        raise ValueError(f"status must be one of {STATUSES}")
    con = connect()
    ts = now()
    n = con.execute("UPDATE applications SET status = ?, status_at = ?, "
                    "notes = CASE WHEN ? IS NULL THEN notes ELSE COALESCE(notes || char(10), '') || ? END "
                    "WHERE id = ?", (status, ts, note, f"{ts[:10]}: {note}" if note else None, app_id)).rowcount
    if not n:
        raise ValueError(f"No application with id {app_id}")
    add_event(con, app_id, "status_manual", status + (f" - {note}" if note else ""))
    con.commit()
    if status in ("interview", "offer"):
        save_positive_example(app_id)


def delete_app(app_id):
    """Remove an application completely (for test entries). Files in applications/ are kept."""
    con = connect()
    app = get_app(app_id)
    if not app:
        raise ValueError(f"No application with id {app_id}")
    for table, col in (("events", "app_id"), ("messages", "app_id"), ("rounds", "app_id"), ("applications", "id")):
        con.execute(f"DELETE FROM {table} WHERE {col} = ?", (app_id,))
    con.commit()
    return app


# ---------- reads ----------

def list_apps(status=None, since=None, until=None, q=None):
    sql, args = "SELECT * FROM applications WHERE 1=1", []
    if status:
        sql += " AND status = ?"; args.append(status)
    if since:
        sql += " AND sent_at >= ?"; args.append(since)
    if until:
        sql += " AND sent_at < date(?, '+1 day')"; args.append(until)
    if q:
        sql += " AND (company LIKE ? OR position LIKE ? OR email LIKE ?)"; args += [f"%{q}%"] * 3
    out = rows(connect().execute(sql + " ORDER BY sent_at DESC", args))
    for a in out:
        a["followup_due"] = is_followup_due(a)
        a.pop("company_norm", None); a.pop("position_norm", None)
    return out


def is_followup_due(a):
    if a["status"] not in OPEN or a["followups"] >= MAX_FOLLOWUPS:
        return False
    d = days_since(a["last_contact_at"] or a["sent_at"])
    return d is not None and d >= FOLLOWUP_DAYS


def due_followups():
    return [a for a in list_apps() if a["followup_due"]]


def events(app_id=None):
    con = connect()
    if app_id:
        return rows(con.execute("SELECT * FROM events WHERE app_id = ? ORDER BY at", (app_id,)))
    return rows(con.execute("SELECT * FROM events ORDER BY at"))


# ---------- learning from outcomes (multi-armed bandit) ----------
# reward: how good was the result of an email.
REWARD = {"offer": 1.0, "interview": 1.0, "replied": 0.6, "rejected": 0.3,
          "no_response": 0.0, "sent": 0.0, "followed_up": 0.0}
STYLES = ["short", "descriptive", "customized"]


def _length_bucket(n):
    if not n:
        return None
    return "under 120 words" if n < 120 else "120-200 words" if n <= 200 else "over 200 words"


def insights():
    """Mean reward per style / length / option / position, with a UCB1 style recommendation."""
    apps = [a for a in list_apps() if a["status"] not in ("bounced", "failed", *CLOSED_BY_YOU)]
    # only judge emails that had a fair chance to get a reply
    judged = [a for a in apps if a["status"] not in OPEN or (days_since(a["sent_at"]) or 0) >= 7]

    def group(keyfn):
        g = {}
        for a in judged:
            keys = keyfn(a)
            for k in (keys if isinstance(keys, list) else [keys]):
                if k:
                    g.setdefault(k, []).append(REWARD.get(a["status"], 0.0))
        return {k: {"emails": len(v), "avg_reward": round(sum(v) / len(v), 2),
                    "response_rate": round(sum(1 for x in v if x > 0) / len(v), 2)} for k, v in
                sorted(g.items(), key=lambda kv: -sum(kv[1]) / len(kv[1]))}

    by_style = group(lambda a: a["style"])
    total = sum(s["emails"] for s in by_style.values())
    ucb = {}
    for s in STYLES:
        st = by_style.get(s)
        ucb[s] = float("inf") if not st else st["avg_reward"] + math.sqrt(2 * math.log(max(total, 1)) / st["emails"])
    if total < 5:
        rec = {"style": None, "why": f"Only {total} judged emails so far. Not enough data; pick the style you like."}
    else:
        best = max(ucb, key=ucb.get)
        why = ("never tried yet, worth testing" if ucb[best] == float("inf") else
               f"best balance of results ({by_style[best]['avg_reward']} avg reward over "
               f"{by_style[best]['emails']} emails) and still-uncertain options")
        rec = {"style": best, "why": why}
    return {
        "judged_emails": len(judged),
        "reward_scale": REWARD,
        "recommended_style": rec,
        "by_style": by_style,
        "by_length": group(lambda a: _length_bucket(a["word_count"])),
        "by_included_item": group(lambda a: json.loads(a["options"] or "[]")),
        "by_position_folder": group(lambda a: a["folder"]),
    }


# ---------- learning from your edits ----------

def save_positive_example(app_id):
    a = get_app(app_id)
    if not a or not a.get("body"):
        return
    d = ROOT / "examples" / "auto"
    d.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^A-Za-z0-9]+", "-", f"{a['company']}-{a['position']}").strip("-")
    (d / f"{app_id}_{slug}.txt").write_text(
        f"Result: {a['status']}\nStyle: {a['style']}\nSubject: {a['subject']}\n\n{a['body']}\n")
    log_feedback({"kind": "outcome", "app_id": app_id, "status": a["status"], "style": a["style"]})


def log_feedback(rec):
    LEARN_DIR.mkdir(exist_ok=True)
    rec = {"at": now(), **rec}
    with (LEARN_DIR / "feedback.jsonl").open("a") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")


_LESSON = re.compile(r"^- \[x(\d+)\] (.+?) \(last: (\d{4}-\d{2}-\d{2})\)$")
LESSONS_HEADER = """# Lessons learned from your edits

The agent reads this before writing every email. Lessons seen more often (higher xN) matter more.
Only the 30 strongest are kept here; the rest are in lessons_archive.md. You can edit or delete lines by hand.

"""


MAX_ACTIVE_LESSONS = 30   # the AI reads only these before writing; the rest wait in lessons_archive.md
ARCHIVE_HEADER = """# Archived lessons

Not read by the AI, to keep its instructions short. A lesson moves back to lessons.md when it
comes up often enough to be in the top 30 again. You can edit or delete lines by hand.

"""


def add_lesson(text):
    """Add a lesson, or bump its count if a similar one exists. Returns the count.
    The 30 strongest lessons go in lessons.md (read before every email), the rest in lessons_archive.md."""
    LEARN_DIR.mkdir(exist_ok=True)
    path, archive = LEARN_DIR / "lessons.md", LEARN_DIR / "lessons_archive.md"
    items = []
    for f in (path, archive):  # each lesson lives in exactly one file, so hand edits and deletions are kept
        if f.exists():
            for line in f.read_text().splitlines():
                m = _LESSON.match(line.strip())
                if m:
                    items.append([int(m[1]), m[2], m[3]])
    text = " ".join(text.split()).rstrip(".")
    today = now()[:10]
    for it in items:
        if similar(it[1].lower(), text.lower(), 0.8):
            it[0] += 1; it[2] = today; count = it[0]
            break
    else:
        items.append([1, text, today]); count = 1
    items.sort(key=lambda x: x[2], reverse=True)  # most recent first ...
    items.sort(key=lambda x: -x[0])               # ... then most seen first (sort is stable)
    active, rest = items[:MAX_ACTIVE_LESSONS], items[MAX_ACTIVE_LESSONS:]
    fmt = lambda xs: "\n".join(f"- [x{c}] {t} (last: {d})" for c, t, d in xs) + "\n"
    note = f"\n<!-- {len(rest)} more lesson(s) in lessons_archive.md -->\n" if rest else ""
    path.write_text(LESSONS_HEADER + fmt(active) + note)
    if rest or archive.exists():
        archive.write_text(ARCHIVE_HEADER + (fmt(rest) if rest else ""))
    return count


# ---------- selection result + hiring rounds ----------

ROUND_RESULTS = ["scheduled", "waiting_result", "cleared", "not_cleared", "skipped"]
PENDING_ROUND = ("scheduled", "waiting_result")
# the selection result is the application status seen from your side
OUTCOME_STATUS = {"in_process": "interview", "selected": "offer", "not_selected": "rejected", "withdrawn": "withdrawn",
                  "not_relevant": "not_relevant", "other": "other"}
OUTCOMES = ("waiting", *OUTCOME_STATUS)


def outcome_of(status, n_rounds=0):
    if status == "offer":
        return "selected"
    if status == "rejected":
        return "not_selected"
    if status in CLOSED_BY_YOU:
        return status
    if status == "interview" or n_rounds:
        return "in_process"
    return "waiting"


def set_outcome(app_id, outcome, note=None, reason=None):
    """outcome: waiting | in_process | selected | not_selected | withdrawn | not_relevant | other.
    reason: why it is not relevant, or what is wrong (e.g. 'Fraud / scam: asked for a training fee').
    Needed for 'other', optional for 'not_relevant', cleared for the rest."""
    reason = " ".join((reason or "").split())[:300] or None
    if outcome == "other" and not reason:
        raise ValueError("Say what it is, e.g. 'Fraud / scam'")
    app = get_app(app_id)
    if not app:
        raise ValueError(f"No application with id {app_id}")
    if outcome == "waiting":
        status = "followed_up" if app["followups"] else "sent"
    elif outcome in OUTCOME_STATUS:
        status = OUTCOME_STATUS[outcome]
    else:
        raise ValueError("outcome must be one of " + ", ".join(OUTCOMES))
    if status in ("not_relevant", "other") and reason:
        note = f"{'Not relevant' if status == 'not_relevant' else 'Other'}: {reason}"
    if status != app["status"]:
        update_status(app_id, status, note)
    elif reason != app.get("reason") and status in ("not_relevant", "other"):
        con = connect()
        add_event(con, app_id, "reason", reason or "(removed)")
        con.commit()
    con = connect()
    keep = reason if status in ("not_relevant", "other") else None
    if keep != app.get("reason"):
        con.execute("UPDATE applications SET reason=? WHERE id=?", (keep, app_id))
        con.commit()
    last = con.execute(f"SELECT id FROM rounds WHERE app_id=? AND result IN {PENDING_ROUND} ORDER BY coalesce(date,''), id DESC",
                       (app_id,)).fetchall()
    if last and outcome in ("selected", "not_selected"):
        con.execute("UPDATE rounds SET result=? WHERE id=?",
                    ("cleared" if outcome == "selected" else "not_cleared", last[-1][0]))
        con.commit()


_ROUND_RULES = [
    (r"assessment|online test|aptitude|coding (test|challenge)|hackerrank|codility|mettl|\bshl\b|hirevue|test link|"
     r"\bnla\b|kaggle round", "Online assessment"),
    (r"walk[- ]?in|recruitment drive|hiring drive|in-person drive|campus drive", "Recruitment drive"),
    (r"assignment|take[- ]home|technical task", "Assignment"),
    (r"group discussion|\bgd round", "Group discussion"),
    (r"\bhr (round|interview|discussion)|hr screening", "HR round"),
    (r"managerial|manager round|hiring manager (round|interview)", "Managerial round"),
    (r"screening call|intro(ductory)? call|phone (screen|call)", "Screening call"),
    (r"technical|tech round|coding interview|\br\d\b|round\s*-?\s*\d", "Technical round"),
]


def round_name(subject, body=""):
    for text in (subject or "", (body or "")[:1500]):
        num = re.search(r"\b(?:round\s*-?\s*|r)(\d)\b", text, re.I)
        for pat, name in _ROUND_RULES:
            if re.search(pat, text, re.I):
                return name + (f" {num.group(1)}" if num and name in ("Technical round", "Online assessment") else "")
    return "Interview"


def add_round(app_id, name, date=None, result="scheduled", notes=None, source="manual", message_id=None,
              subject=None, con=None, set_status=True):
    if result not in ROUND_RESULTS:
        raise ValueError(f"result must be one of {ROUND_RESULTS}")
    own = con is None
    con = con or connect()
    cur = con.execute("INSERT OR IGNORE INTO rounds(app_id, name, date, result, notes, source, message_id, subject, created_at) "
                      "VALUES (?,?,?,?,?,?,?,?,?)", (app_id, name.strip(), date, result, notes, source, message_id, subject, now()))
    if set_status:
        a = con.execute("SELECT status FROM applications WHERE id=?", (app_id,)).fetchone()
        if a and a[0] in ("sent", "followed_up", "replied", "no_response"):
            con.execute("UPDATE applications SET status='interview', status_at=? WHERE id=?", (now(), app_id))
            add_event(con, app_id, "status_auto" if source == "email" else "status_manual", f"{a[0]} -> interview (round added)")
    add_event(con, app_id, "round_added", f"{name} {date or ''} ({source})")
    if own:
        con.commit()
    return cur.lastrowid


def update_round(round_id, **fields):
    allowed = {k: v for k, v in fields.items() if k in ("name", "date", "result", "notes") and v is not None}
    if "result" in allowed and allowed["result"] not in ROUND_RESULTS:
        raise ValueError(f"result must be one of {ROUND_RESULTS}")
    if not allowed:
        return
    con = connect()
    con.execute(f"UPDATE rounds SET {', '.join(k + '=?' for k in allowed)} WHERE id=?", (*allowed.values(), round_id))
    con.commit()


def delete_round(round_id):
    con = connect()
    con.execute("DELETE FROM rounds WHERE id=?", (round_id,))
    con.commit()


def apply_mail_event(con, app_id, category, subject, body, when, message_id, set_status=True):
    """An email about this application said: interview/assessment (new round), offer, or rejection.
    Updates rounds the way a person would: a new round invite means the previous round was cleared."""
    day = (when or now())[:10]
    pending = con.execute(f"SELECT * FROM rounds WHERE app_id=? AND result IN {PENDING_ROUND} ORDER BY coalesce(date,''), id",
                          (app_id,)).fetchall()
    if category == "interview":
        name = round_name(subject, body)
        # same round mentioned again (reminder, result mail, venue details): not a new round
        if con.execute("SELECT 1 FROM rounds WHERE app_id=? AND (message_id=? OR (name=? AND (date=? OR result IN "
                       f"{PENDING_ROUND})))", (app_id, message_id, name, day)).fetchone():
            return None
        for r in pending:  # invited to a new round, so the earlier one was cleared
            if (r["date"] or "") < day:
                con.execute("UPDATE rounds SET result='cleared' WHERE id=?", (r["id"],))
        a = con.execute("SELECT status FROM applications WHERE id=?", (app_id,)).fetchone()
        last_no = con.execute("SELECT max(date) FROM rounds WHERE app_id=? AND result='not_cleared'", (app_id,)).fetchone()[0]
        if set_status and a and a[0] == "rejected" and last_no and last_no < day:
            # a new invite well after a rejection: a new chance with this company
            con.execute("UPDATE applications SET status='interview', status_at=? WHERE id=?", (now(), app_id))
            add_event(con, app_id, "status_auto", f"rejected -> interview (new invite: {subject})")
        return add_round(app_id, name, day, "scheduled", None, "email", message_id, subject, con=con, set_status=set_status)
    if category in ("offer", "rejection", "rejected"):
        for r in pending[:-1]:  # you got past the earlier rounds to reach the last one
            con.execute("UPDATE rounds SET result='cleared' WHERE id=?", (r["id"],))
        if pending:
            con.execute("UPDATE rounds SET result=? WHERE id=?",
                        ("cleared" if category == "offer" else "not_cleared", pending[-1]["id"]))
        if set_status:
            new = "offer" if category == "offer" else "rejected"
            a = con.execute("SELECT status FROM applications WHERE id=?", (app_id,)).fetchone()
            if a and a[0] not in (new, "offer", *CLOSED_BY_YOU):
                con.execute("UPDATE applications SET status=?, status_at=? WHERE id=?", (new, now(), app_id))
                add_event(con, app_id, "status_auto", f"{a[0]} -> {new} (email: {subject})")
    return None


def find_app_for_company(con, company, position=None):
    """Best tracked application for a company name (prefers the same position, then the latest)."""
    cn = norm_company(company)
    if not cn or cn.startswith("unknown"):
        return None
    hits = [dict(r) for r in con.execute("SELECT * FROM applications WHERE status NOT IN ('failed','bounced') ORDER BY sent_at")
            if similar(r["company_norm"], cn)]
    if not hits:
        return None
    pn = norm_position(position or "")
    same = [h for h in hits if pn and similar(h["position_norm"], pn, 0.7)]
    return (same or hits)[-1]


PROGRESS_CATEGORIES = ("interview", "offer", "rejection")


def sync_inbound_progress(con):
    """Recruiter emails about interviews / offers / rejections for companies you already track:
    add the round or result to that application. Returns how many were linked."""
    n = 0
    rows = con.execute(f"SELECT * FROM inbound WHERE app_id IS NULL AND status IN ('new','done') "
                       f"AND category IN {PROGRESS_CATEGORIES} ORDER BY received_at").fetchall()
    for r in rows:
        app = find_app_for_company(con, r["company"], r["position"])
        if not app:
            continue
        apply_mail_event(con, app["id"], r["category"], r["subject"], r["snippet"], r["received_at"], r["message_id"])
        con.execute("UPDATE inbound SET status='tracked', app_id=? WHERE id=?", (app["id"], r["id"]))
        n += 1
    con.commit()
    return n


def suggestion_action(inbound_id, action, company=None, position=None):
    """A progress email for a company you don't track yet: add (start tracking + add the round/result) or dismiss."""
    con = connect()
    r = con.execute("SELECT * FROM inbound WHERE id=?", (inbound_id,)).fetchone()
    if not r:
        raise ValueError(f"No email {inbound_id}")
    if action == "dismiss":
        con.execute("UPDATE inbound SET status='done' , app_id=-1 WHERE id=?", (inbound_id,))
        con.commit()
        return None
    company = (company or r["company"] or "Unknown company").strip()
    position = (position or r["position"] or "Unknown position").strip()
    app = find_app_for_company(con, company, position)
    app_id = app["id"] if app else add_application_row(
        con, company=company, position=position, email=r["from_addr"], subject=r["subject"], body="",
        sent_at=r["received_at"], status="sent", source="portal", note="added from an email about your hiring process")
    apply_mail_event(con, app_id, r["category"], r["subject"], r["snippet"], r["received_at"], r["message_id"])
    con.execute("UPDATE inbound SET status='tracked', app_id=? WHERE id=?", (app_id, inbound_id))
    con.commit()
    return app_id


def add_company(company, position, email="", applied_at=None, via="manual"):
    """Track a company you applied to outside email (portal, referral, campus...)."""
    if not company.strip() or not position.strip():
        raise ValueError("company and position are needed")
    con = connect()
    app_id = add_application_row(con, company=company.strip(), position=position.strip(), email=email.strip(),
                                 subject="", body="", sent_at=(applied_at or now()[:10]) + ("" if applied_at and "T" in applied_at else "T09:00:00"),
                                 status="sent", source=via or "manual", note="added by hand on the Selection & rounds page")
    con.commit()
    return app_id


def progress():
    """Everything the Selection & rounds page needs."""
    con = connect()
    apps = rows(con.execute("SELECT id, company, position, email, sent_at, status, status_at, source, followups, "
                            "last_reply_at, last_reply_snippet, notes, reason FROM applications "
                            "WHERE status NOT IN ('failed','bounced') ORDER BY sent_at DESC"))
    by_app = {}
    for r in rows(con.execute("SELECT * FROM rounds ORDER BY coalesce(date,'9999'), id")):
        by_app.setdefault(r["app_id"], []).append(r)
    for a in apps:
        a["rounds"] = by_app.get(a["id"], [])
        a["outcome"] = outcome_of(a["status"], len(a["rounds"]))
    sugg = rows(con.execute(f"SELECT id, received_at, from_addr, from_name, company, position, subject, snippet, category, thread_id "
                            f"FROM inbound WHERE app_id IS NULL AND status IN ('new','done') "
                            f"AND category IN {PROGRESS_CATEGORIES} ORDER BY received_at DESC"))
    for g in sugg:
        g["round"] = round_name(g["subject"], g["snippet"]) if g["category"] == "interview" else None
    return {"apps": apps, "suggestions": sugg, "round_results": ROUND_RESULTS, "history": history(con)}


def history(con=None):
    """Every company, position, recruiter email and round name you have used or received, for type-ahead suggestions."""
    con = con or connect()
    out = {}

    def add(kind, value, when, src, company=None):
        value = (value or "").strip()
        if not value or value.lower().startswith("unknown") or \
                (kind == "Position" and re.search(r"^applying\b|\b(the|a|an|of|for)$", value, re.I)):
            return
        k = (kind, value.lower())
        e = out.setdefault(k, {"kind": kind, "value": value, "n": 0, "last": "", "src": set(), "companies": set()})
        e["n"] += 1
        e["last"] = max(e["last"], (when or "")[:10])
        e["src"].add(src)
        if company:
            e["companies"].add(company.lower())

    for r in con.execute("SELECT company, position, email, sent_at FROM applications"):
        add("Company", r[0], r[3], "applied"); add("Position", r[1], r[3], "applied", r[0]); add("Email", r[2], r[3], "applied", r[0])
    for r in con.execute("SELECT company, position, from_addr, received_at FROM inbound WHERE status != 'ignored'"):
        add("Company", r[0], r[3], "emailed you"); add("Position", r[1], r[3], "emailed you", r[0])
        add("Email", r[2], r[3], "emailed you", r[0])
    for r in con.execute("SELECT name, date FROM rounds"):
        add("Round", r[0], r[1], "used")
    res = []
    for e in out.values():
        what = "applied" if e["kind"] != "Round" else "used"
        note = f"{e['n']}× " + " + ".join(sorted(e["src"])) + (f" · last {e['last']}" if e["last"] else "")
        res.append({"kind": e["kind"], "value": e["value"], "n": e["n"], "last": e["last"], "note": note,
                    "companies": sorted(e["companies"])})
    return res
