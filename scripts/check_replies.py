#!/usr/bin/env python3
"""Daily status check: read Gmail over IMAP (read-only) and update the tracker.

Finds replies to your applications, sorts them into replied / interview / rejected / offer,
detects bounced emails, marks old ones as no_response, lists follow-ups that are due,
writes applications/daily_report.md and shows a desktop notification.

  python3 scripts/check_replies.py            # normal run (the daily timer runs this)
  python3 scripts/check_replies.py --dry-run  # show what would change, change nothing
  python3 scripts/check_replies.py --from 2026-01-01 --to 2026-08-31   # also import job mail from that range
"""
import datetime as dt
import email
import imaplib
import re
import subprocess
import sys
import unicodedata
from email.header import decode_header, make_header
from email.utils import getaddresses, parsedate_to_datetime

import jobx_db as db
from send_mail import load_env

DRY = "--dry-run" in sys.argv


def plain_addr(a):
    """'𝗶𝗻𝗳𝗼@x.com' (fancy Unicode letters copied from a post) -> 'info@x.com'."""
    return unicodedata.normalize("NFKC", a or "").strip().lower()


def addrs(msg, *fields):
    """Decoded, normalised addresses from headers like To / Cc / From, as [(name, address, was_fancy)]."""
    out = []
    for f in fields:
        # raw_items: the header text as received (get_all turns raw UTF-8 bytes into "?" marks)
        for v in [v for k, v in msg.raw_items() if k.lower() == f.lower()]:
            v = fix_raw(v)
            try:
                v = str(make_header(decode_header(v)))
            except Exception:
                v = str(v)
            for name, a in getaddresses([v]):
                if a:
                    plain = plain_addr(a)
                    out.append((name, plain, plain != a.strip().lower()))
    return out


def _arg_date(flag):
    return dt.date.fromisoformat(sys.argv[sys.argv.index(flag) + 1]) if flag in sys.argv else None


RANGE_FROM, RANGE_TO = _arg_date("--from"), _arg_date("--to")
PUBLIC_DOMAINS = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.in", "outlook.com", "hotmail.com",
                  "live.com", "icloud.com", "rediffmail.com", "proton.me", "protonmail.com", "aol.com"}
NOREPLY = re.compile(r"no-?reply|do-?not-?reply|notifications?@|mailer-daemon|postmaster", re.I)
# job sites and hiring systems send everyone's mail from one address: not a reply channel for one application
# (their news for you is matched by company name in the recruiter-email scan instead)
SHARED_SENDER = re.compile(
    r"no-?reply|do-?not-?reply|notifications?@|@(?:[\w-]+\.)*(?:linkedin|naukri|indeed|unstop|internshala|foundit|instahyre|"
    r"wellfound|hirist|glassdoor|myworkday|workablemail|greenhouse(?:-mail)?|lever|ashbyhq|smartrecruiters|icims|"
    r"hirevue(?:-app)?|sparkhire|zohorecruit|darwinbox|keka)\.", re.I)

OFFER = re.compile(r"pleased to offer|offer letter|extend (an|the) offer|job offer", re.I)
REJECT = re.compile(r"unfortunately|not (be )?moving forward|move forward with other|decided to (pursue|proceed) with other|"
                    r"not been selected|will not be proceeding|regret to inform|position has been filled|"
                    r"not (a )?(right )?fit|other candidates|not shortlisted|unable to offer", re.I)
INTERVIEW = re.compile(r"interview|schedule (a|the)? ?(call|meeting|chat)|your availability|next round|"
                       r"assessment|assignment|shortlisted|technical round|hr round|calendly|meet\.google|zoom\.us|"
                       r"teams\.microsoft|available for a (call|chat)", re.I)

# which automatic change is allowed from which current status
ALLOWED = {
    "offer": {"sent", "followed_up", "replied", "interview", "no_response", "rejected"},
    "rejected": {"sent", "followed_up", "replied", "interview", "no_response"},
    "interview": {"sent", "followed_up", "replied", "no_response"},
    "replied": {"sent", "followed_up", "no_response"},
}


def fix_raw(v):
    """Header sent as raw UTF-8 bytes (not =?utf-8?...?=): Python keeps them as escapes; turn them back into text."""
    v = str(v or "")
    if any("\udc80" <= ch <= "\udcff" for ch in v):
        v = v.encode("ascii", "surrogateescape").decode("utf-8", "replace")
    return v


def header(msg, name):
    """Decoded header text, also when it was sent as raw UTF-8 (msg.get would give '?' marks)."""
    text = hdr(fix_raw(next((v for k, v in msg.raw_items() if k.lower() == name.lower()), "")))
    return re.sub(r"\s*\r?\n[ \t]*", " ", text).strip()  # long subjects are split over lines in the raw email


def hdr(v):
    try:
        return str(make_header(decode_header(v or "")))
    except Exception:
        return v or ""


def body_text(msg):
    parts = msg.walk() if msg.is_multipart() else [msg]
    html = ""
    for p in parts:
        if p.get_content_maintype() == "multipart" or p.get_filename():
            continue
        try:
            text = p.get_payload(decode=True).decode(p.get_content_charset() or "utf-8", "replace")
        except Exception:
            continue
        if p.get_content_type() == "text/plain":
            return text
        if p.get_content_type() == "text/html" and not html:
            html = re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style).*?</\1>", " ", text))
    return html


def strip_quoted(text):
    """Keep only the new part of a reply (drop the quoted original)."""
    out = []
    for line in text.splitlines():
        if line.startswith(">") or re.match(r"^On .+wrote:$", line.strip()):
            break
        out.append(line)
    return "\n".join(out)


def classify(text):
    if OFFER.search(text):
        return "offer"
    if REJECT.search(text):
        return "rejected"
    if INTERVIEW.search(text):
        return "interview"
    return "replied"


def imap_date(iso):
    return dt.datetime.fromisoformat(iso).strftime("%d-%b-%Y")


def notify(title, text):
    try:
        subprocess.run(["notify-send", "-a", "Jobx", title, text], timeout=5, check=False)
    except Exception:
        pass


def main():
    env = load_env()
    me = env["SMTP_USER"].lower()
    con = db.connect()

    M = imaplib.IMAP4_SSL(env.get("IMAP_HOST", "imap.gmail.com"), 993)
    M.login(env["SMTP_USER"], env["SMTP_PASS"])
    box = "INBOX"
    typ, boxes = M.list()
    for b in boxes or []:
        line = b.decode(errors="replace")
        if "\\All" in line:  # Gmail "All Mail", so archived/labelled replies are found too
            box = line.rsplit(' "/" ', 1)[-1].strip()
            break
    M.select(box, readonly=True)

    # first: find applications sent from phone/web and recruiter emails (adds to the tracker / review list)
    import mail_scan
    scan = mail_scan.run(M, con, me, DRY)
    if RANGE_FROM:  # history import for a date range picked on the dashboard
        old = mail_scan.run(M, con, me, DRY, start=RANGE_FROM, end=RANGE_TO or dt.date.today())
        for k in ("added", "review", "inbound", "auto_tracked"):
            scan[k] += old[k]

    # watch for replies over everything you imported (at least the last 400 days)
    since = min(filter(None, [db.kv_get(con, "scanned_from"), (dt.date.today() - dt.timedelta(days=400)).isoformat()]))
    watch = db.rows(con.execute(
        "SELECT * FROM applications WHERE status IN ('sent','followed_up','replied','interview','no_response') "
        "AND sent_at >= ?", (since,)))
    # companies added by hand may have no email; job-site senders are not watched (see SHARED_SENDER)
    watch = [w for w in watch if "@" in (w["email"] or "") and not SHARED_SENDER.search(w["email"])]
    msgid_to_app = {r["message_id"]: r["app_id"] for r in db.rows(con.execute("SELECT * FROM messages"))}
    seen = {r["message_id"] for r in db.rows(con.execute("SELECT message_id FROM seen"))}

    def search(*criteria):
        typ, data = M.search(None, *criteria)
        return data[0].split() if typ == "OK" and data and data[0] else []

    def fetch_many(nums, what):
        """Fetch many messages in one request per 100. Returns {num: bytes}."""
        out = {}
        nums = sorted(set(nums), key=int)
        for i in range(0, len(nums), 100):
            typ, data = M.fetch(b",".join(nums[i:i + 100]), what)
            for d in data or []:
                if isinstance(d, tuple):
                    out[d[0].split()[0]] = d[1]
        return out

    candidates, bounces = set(), []
    earliest = min((a["sent_at"] for a in watch), default=None)
    if earliest:
        domains = {a["email"].split("@")[-1].lower() for a in watch} - PUBLIC_DOMAINS
        if "X-GM-EXT-1" in M.capabilities:
            # Gmail's own indexed search: up to 20 senders per request, plus whole threads of our sent emails
            after = (dt.date.fromisoformat(earliest[:10]) - dt.timedelta(days=1)).strftime("%Y/%m/%d")
            # Gmail search takes plain ASCII only; a broken address is skipped, not a crash
            terms = sorted(t for t in {f"from:{a['email'].lower()}" for a in watch} | {f"from:{d}" for d in domains}
                           if t.isascii() and '"' not in t)
            for i in range(0, len(terms), 20):
                candidates.update(search("X-GM-RAW", '"{' + " ".join(terms[i:i + 20]) + "} after:" + after + '"'))
            ids = [m.strip().strip("<>") for m in msgid_to_app]
            threads = set()
            for i in range(0, len(ids), 20):
                nums = search("X-GM-RAW", '"{' + " ".join(f"rfc822msgid:{x}" for x in ids[i:i + 20]) + '}"')
                if nums:
                    typ, data = M.fetch(b",".join(nums), "(X-GM-THRID)")
                    for d in data or []:
                        line = d if isinstance(d, bytes) else d[0]
                        m = re.search(rb"X-GM-THRID (\d+)", line or b"")
                        if m:
                            threads.add(m.group(1).decode())
            threads = sorted(threads)
            for i in range(0, len(threads), 25):
                chunk = threads[i:i + 25]
                crit = f"X-GM-THRID {chunk[-1]}"
                for t in reversed(chunk[:-1]):
                    crit = f"OR X-GM-THRID {t} ({crit})"
                candidates.update(search(f"({crit})"))
            bounces = search("X-GM-RAW", f'"from:mailer-daemon after:{after}"')
        else:
            # any other mail server: standard IMAP search, one address at a time
            since = imap_date(earliest)
            for addr in sorted({a["email"] for a in watch}):
                candidates.update(search(f'(FROM "{addr}" SINCE {since})'))
            for d in domains:
                candidates.update(search(f'(FROM "@{d}" SINCE {since})'))
            for mid in msgid_to_app:
                candidates.update(search(f'(HEADER References "{mid}")'))
            bounces = search(f'(FROM "mailer-daemon" SINCE {since})')

    # cheap header-only pass first: skip mail we already handled or sent ourselves
    fresh = []
    for num, raw in fetch_many(candidates, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM)])").items():
        h = email.message_from_bytes(raw)
        mid = (h.get("Message-ID") or "").strip()
        sender = (addrs(h, "From") or [("", "", False)])[0][1]
        if mid and mid not in seen and mid not in msgid_to_app and sender != me:
            fresh.append(num)

    apps = {a["id"]: a for a in db.rows(con.execute("SELECT * FROM applications"))}
    by_email, by_domain = {}, {}
    for a in sorted(watch, key=lambda x: x["sent_at"]):
        by_email.setdefault(a["email"].lower(), []).append(a["id"])
        d = a["email"].split("@")[-1].lower()
        if d not in PUBLIC_DOMAINS:
            by_domain.setdefault(d, []).append(a["id"])

    def latest_before(ids, when):
        ok = [i for i in ids if dt.datetime.fromisoformat(apps[i]["sent_at"]) - dt.timedelta(minutes=5) <= when]
        return ok[-1] if ok else None

    changes, new_replies = [], []
    for num, raw in fetch_many(fresh, "(BODY.PEEK[])").items():
        msg = email.message_from_bytes(raw)
        mid = (msg.get("Message-ID") or "").strip()
        sender = (addrs(msg, "From") or [("", "", False)])[0][1]
        subject = header(msg, "Subject")
        text = strip_quoted(body_text(msg))
        try:
            when = parsedate_to_datetime(msg.get("Date")).astimezone().replace(tzinfo=None)
        except Exception:
            when = dt.datetime.now()
        refs = (msg.get("In-Reply-To", "") + " " + msg.get("References", "")).split()
        app_id = next((msgid_to_app[r] for r in refs if r in msgid_to_app), None)
        if app_id is None:
            app_id = latest_before(by_email.get(sender, []), when)
        if app_id is None:
            # a domain-only match must look like it is about the application
            dom = by_domain.get(sender.split("@")[-1], [])
            about = re.search(r"application|applied|interview|candidate|resume|cv|position|role|opening", subject + text[:1500], re.I)
            if dom and about and not (NOREPLY.search(sender) and not re.search(r"application|applied|interview|candidate", subject + text[:1500], re.I)):
                app_id = latest_before(dom, when)
        a = apps.get(app_id)
        if not a or when < dt.datetime.fromisoformat(a["sent_at"]) - dt.timedelta(minutes=5):
            continue
        new_status = classify(subject + "\n" + text)
        snippet = " ".join(text.split())[:240]
        new_replies.append((a, new_status, sender, subject, snippet))
        if not DRY:
            con.execute("INSERT OR IGNORE INTO seen VALUES (?,?)", (mid, db.now()))
            con.execute("UPDATE applications SET last_reply_at=?, last_reply_from=?, last_reply_snippet=? WHERE id=?",
                        (when.isoformat(timespec="seconds"), sender, snippet, a["id"]))
            db.add_event(con, a["id"], "reply", f"{new_status} | {sender} | {subject}")
            if new_status in ("interview", "offer", "rejected"):  # rounds / result on the Selection & rounds page
                db.apply_mail_event(con, a["id"], new_status, subject, text, when.isoformat(timespec="seconds"), mid,
                                    set_status=False)
        if a["status"] in ALLOWED[new_status]:
            changes.append((a, a["status"], new_status))
            if not DRY:
                con.execute("UPDATE applications SET status=?, status_at=? WHERE id=?", (new_status, db.now(), a["id"]))
                db.add_event(con, a["id"], "status_auto", f"{a['status']} -> {new_status}")
            a["status"] = new_status

    for num, raw in fetch_many(bounces, "(BODY.PEEK[])").items():
        msg = email.message_from_bytes(raw)
        mid = (msg.get("Message-ID") or "").strip()
        if mid in seen:
            continue
        low = raw.decode(errors="replace").lower()
        for a in watch:
            if a["email"].lower() in low and a["status"] in ("sent", "followed_up"):
                changes.append((a, a["status"], "bounced"))
                if not DRY:
                    con.execute("UPDATE applications SET status='bounced', status_at=?, error=? WHERE id=?",
                                (db.now(), "Bounced: address not reachable", a["id"]))
                    db.add_event(con, a["id"], "status_auto", f"{a['status']} -> bounced")
                a["status"] = "bounced"
        if not DRY and mid:
            con.execute("INSERT OR IGNORE INTO seen VALUES (?,?)", (mid, db.now()))
    M.logout()

    # quiet ones -> no_response
    for a in apps.values():
        if a["status"] not in db.OPEN:
            continue
        quiet = db.days_since(a["last_contact_at"] or a["sent_at"]) or 0
        if (a["followups"] >= db.MAX_FOLLOWUPS and quiet >= 14) or (db.days_since(a["sent_at"]) or 0) >= db.NO_RESPONSE_DAYS:
            changes.append((a, a["status"], "no_response"))
            if not DRY:
                con.execute("UPDATE applications SET status='no_response', status_at=? WHERE id=?", (db.now(), a["id"]))
                db.add_event(con, a["id"], "status_auto", f"{a['status']} -> no_response")
    if not DRY:
        con.commit()
        for a, old, new in changes:
            if new in ("interview", "offer"):
                db.save_positive_example(a["id"])

    due = db.due_followups()
    today = dt.date.today().isoformat()
    lines = [f"# Jobx daily report - {today}" + (" (dry run)" if DRY else ""), ""]
    lines.append(f"## New replies ({len(new_replies)})")
    lines += [f"- **{a['company']} / {a['position']}**: {st} from {snd}. \"{subj}\" - {snip[:140]}"
              for a, st, snd, subj, snip in new_replies] or ["- none"]
    lines += ["", f"## Status changes ({len(changes)})"]
    lines += [f"- {a['company']} / {a['position']}: {old} -> **{new}**" for a, old, new in changes] or ["- none"]
    cat_label = {"interview": "Interview invite", "offer": "Offer", "rejection": "Rejection",
                 "application_received": "Application received", "outreach": "Recruiter reached out"}
    lines += ["", f"## Recruiter emails ({len(scan['inbound'])} new)"]
    lines += [f"- {cat_label.get(i['category'], i['category'])}: {i['from_name'] or i['from_addr']} <{i['from_addr']}>"
              f" - \"{i['subject']}\"" for i in scan["inbound"]] or ["- none"]
    if scan.get("auto_tracked"):
        lines += ["", f"## Applied on job sites, tracked automatically ({len(scan['auto_tracked'])})"]
        lines += [f"- {c} / {p}" for c, p in scan["auto_tracked"]]
    lines += ["", f"## Sent from your phone / Gmail web ({len(scan['added'])} added, {len(scan['review'])} need your review)"]
    lines += [f"- added: {i['company'] or '?'} / {i['position'] or '?'} -> {i['to_addr']} (\"{i['subject']}\")" for i in scan["added"]]
    lines += [f"- review: {i['to_addr']} \"{i['subject']}\" ({i['reasons']})" for i in scan["review"]]
    if not scan["added"] and not scan["review"]:
        lines.append("- none")
    if scan["note"]:
        lines.append(f"- note: {scan['note']}")
    lines += ["", f"## Follow-ups due ({len(due)})  (run /followup in OpenCode)"]
    lines += [f"- id {d['id']}: {d['company']} / {d['position']} (sent {d['sent_at'][:10]}, follow-ups so far: {d['followups']})"
              for d in due] or ["- none"]
    report = "\n".join(lines) + "\n"
    if not DRY:
        (db.ROOT / "applications" / "daily_report.md").write_text(report)
    print(report)

    interviews = sum(1 for _, s, *_ in new_replies if s in ("interview", "offer"))
    summary = f"{len(new_replies)} new replies" + (f" ({interviews} interview/offer)" if interviews else "") + \
              f", {len(scan['inbound'])} recruiter emails, {len(due)} follow-ups due" + \
              (f", {len(scan['review'])} sent emails to review" if scan["review"] else "")
    if not DRY and (new_replies or due or changes or scan["inbound"] or scan["review"] or scan["added"]):
        notify("Jobx: job email update", summary)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        notify("Jobx: status check failed", str(e)[:200])
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        sys.exit(1)
