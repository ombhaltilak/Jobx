"""Find job-related Gmail that Jobx did not send itself (runs inside the daily check, Gmail only).

1. Applications you sent from your phone or Gmail web (Sent folder):
   clear ones are added to the tracker, unsure ones go to "Needs your review" on the dashboard,
   everything else (personal mail, customer care...) is ignored.
2. Emails recruiters or job portals sent you first (inbox): outreach, interview invites,
   "we received your application", rejections. Shown as "Recruiter emails" on the dashboard.

Matching is rule based (free, no AI calls). Each email gets a score; reasons are stored.
"""
import datetime as dt
import email
import html
import json
import re
from email.utils import getaddresses, parseaddr, parsedate_to_datetime

import check_replies as cr
import jobx_db as db

FIRST_LOOKBACK_DAYS = 90   # first run: how far back to look (older: pick a range on the dashboard to import it)
AUTO_ADD_SCORE = 6         # sent mail with this score or more is added automatically
REVIEW_SCORE = 3           # between REVIEW_SCORE and AUTO_ADD_SCORE -> you review it
INBOUND_SCORE = 4          # recruiter email shown from this score

ATTACH_CV = re.compile(r"resume|\bcv\b|curriculum|biodata", re.I)
SUBJ_APPLY = re.compile(r"\b(application|applying|apply|candidature|candidacy|resume|cv|job id|referral)\b", re.I)
BODY_APPLY = re.compile(
    r"applying for|application for|apply for|interested in (the|this|your) .{0,60}(role|position|opening)|"
    r"(please find|attached|attaching|enclosed).{0,40}(resume|cv)|my (resume|cv) is attached|"
    r"(resume|cv) (is )?attached|considered for the|express my interest", re.I)
JOB_WORDS = re.compile(r"\b(position|role|opening|vacancy|job|hiring|jd|job description|notice period|ctc|lpa|"
                       r"internship|candidate|recruitment)\b", re.I)
NOT_JOB = re.compile(
    r"\b(order|refund|invoice|complaint|ticket|booking|payment|delivery|account number|otp|warranty|"
    r"customer care|customer support|cancell?ation|subscription|bill|emi|loan|insurance|return request|tracking id|"
    r"electricity|recharge|bank)\b", re.I)
# training / marketing words: only used on mail you RECEIVE (your own applications mention certifications and courses)
PROMO = re.compile(r"\b(webinar|masterclass|course|enrol+|workshop|bootcamp|certification program|scholarship|"
                   r"got placed|placement update|placed in|success stor(y|ies)|exam)\b", re.I)
OUTREACH = re.compile(
    r"came across your (profile|resume|cv)|your profile (on|at|in)|we('re| are) hiring|job opportunit|"
    r"exciting opportunit|career opportunit|opening for|position of|role of|"
    r"interested in (this|the|an?) (role|position|opportunity)|share your (updated )?(resume|cv)|"
    r"send (me )?your (updated )?(resume|cv)|looking for (a|an) .{0,40}(engineer|developer|analyst|intern)|"
    r"would you be (interested|open)|open to (new )?(opportunities|a change)", re.I)
OFFER_STRICT = re.compile(r"pleased to offer you|offer letter|extend (an|the) offer to you|offer of employment", re.I)
ACK = re.compile(r"thank(s| you) for (applying|your application|your interest in)|"
                 r"(we have |we've )?received your application|application (has been )?received|"
                 r"your application (for|to|was sent)", re.I)
RECRUITER_TITLE = re.compile(r"recruiter|talent acquisition|human resources|\bhr\b|hiring manager|ta partner|"
                             r"people (team|operations)|staffing|hiring team", re.I)
# real hiring systems (interview invites from these are trusted even if sent from no-reply)
ATS_SYSTEMS = re.compile(r"greenhouse|lever\.co|workday|smartrecruiters|ashbyhq|icims|zohorecruit|darwinbox|keka|"
                         r"shl\.com|hackerrank|hackerearth|mettl|codility|testgorilla|imocha|glider\.ai|"
                         r"freshteam|recruitee|successfactors|taleo|jobvite|bamboohr|teamtailor|workable", re.I)
# automated senders: job alerts, recommendations, newsletters, digests
AUTOMATED = re.compile(r"alert|recommend|newsletter|digest|marketing|promo|community|^info@|^news|updates?@|"
                       r"notification|mailer|campaign|minis\.|redditmail|quora|medium\.com", re.I)
ATS = re.compile(r"greenhouse|lever\.co|workday|smartrecruiters|ashbyhq|icims|zohorecruit|darwinbox|keka|"
                 r"freshteam|recruitee|hirist|instahyre|wellfound|cutshort|naukri|linkedin|indeed|foundit|internshala|unstop|"
                 r"sparkhire|hirevue|hirepro|workable|timesjobs|apna\.co|shine\.com|glassdoor|ambitionbox|talent\.win", re.I)
POSITION_PATTERNS = [
    r"^(?:re:\s*)?(?:resume|cv|application|job application|applying)\s*[-–:|]\s*(?:for\s+)?(.+?)(?:\s+[-–|]\s+|\s+at\s+|$)",
    r"for (?:the |an? )?([\w /&+.#-]{2,50}?) (?:role|position|opening|post)\b",
    r"(?:application|applying|apply)\s*(?:for|:|-|–)\s*(?:the\s+)?(?:post|position|role)?\s*(?:of\s+)?(.+?)(?:\s+(?:at|in|with|@)\s+|\s+[-–|]\s+|$)",
    r"applying for (?:the )?(.+?) (?:role|position|opening|post)",
    r"(?:role|position|post|opening) (?:of|for) (?:an? |the )?(.+?)(?:[.,;\n]| at | with |$)",
]
SKIP_LABELS = {"onmicrosoft", "mg", "invalidemail", "mail", "email", "hr", "careers", "career", "jobs", "job", "recruit", "recruiting", "talent", "apply", "www"}
SLD = {"co", "com", "org", "net", "ac", "gov", "edu"}


FANCY_NOTE = ("the address was typed in fancy Unicode letters (copied from a post?), so it probably never arrived; "
              "resend to {}")


# ---------- guesses ----------

# subjects / sender names used by LinkedIn, Workday, Greenhouse, Lever, Unstop... (company C, position P)
PORTAL_SUBJECTS = [re.compile(p, re.I) for p in (
    r"your application was sent to (?P<c>.+)$",
    r"complete your application to (?P<c>.+)$",
    r"your application (?:to|for) (?P<p>.+?) at (?P<c>.+?)(?: (?:is |has been )?(?:successfully|submitted|received).*)?$",
    r"(?:thank you|thanks) for (?:your )?(?:applying|application|interest)(?: with| to| at| in)? (?P<c>[^!|,:]+?)"
    r"(?:\s*[-–|:]\s*(?P<p>.+?))?[!.]*$",
    r"your application to (?P<c>[^!|,:-]+?)[!.]*$",
    r"(?:news|an? update|update) on your (?P<c>.+?) application",
    r"application (?:received|submitted)\s*[-–|:]\s*(?P<c>.+)$",
)]
SENDER_NAMES = [re.compile(p, re.I) for p in (
    r"^(?P<c>.+?) via ",
    r"^(?:careers?|talent acquisition|recruiting|recruitment|hr(?: department)?|hiring team)\s*[-–|:]\s*(?P<c>.+)$",
    r"^(?P<c>.+?)\s+(?:careers?|recruiting|recruitment|talent acquisition|hr|hiring team|freshers recruitment)$",
)]
NOT_COMPANY = {"linkedin", "workday", "unstop", "naukri", "greenhouse", "lever", "team", "us", "india", "the company", ""}


def _clean_company(c):
    c = re.sub(r"\s+", " ", c or "").strip(" .!-–|:®™\"'")
    return "" if c.lower() in NOT_COMPANY or len(c) > 60 else c


def portal_guess(subject, name=""):
    """(company, position) from a job-site subject line or sender name; blanks if nothing fits."""
    subject = re.sub(r"^(?:re|fwd?):\s*", "", subject or "", flags=re.I).strip()
    for pat in PORTAL_SUBJECTS:
        m = pat.search(subject)
        if m and _clean_company(m.group("c")):
            pos = (m.groupdict().get("p") or "").strip(" .!-–|:")
            return _clean_company(m.group("c")), pos if 2 < len(pos) <= 70 else ""
    for pat in SENDER_NAMES:
        m = pat.search((name or "").strip())
        if m and _clean_company(m.group("c")):
            return _clean_company(m.group("c")), ""
    return "", ""

_OWN = None


def own_info():
    """(names, addresses) that are YOU, from profile.md and resume/master.md: your name, current/past employers,
    college and your email addresses. They are never taken as the company you applied to."""
    global _OWN
    if _OWN is None:
        names, mails = set(), set()
        read = lambda p: p.read_text(errors="replace") if p.exists() else ""
        for line in read(db.ROOT / "profile.md").splitlines():
            m = re.match(r"\s*-\s*([A-Za-z /]+?)\s*:\s*(.+)", line)
            if not m or "(fill in" in m.group(2):
                continue
            key, val = m.group(1).lower(), m.group(2)
            mails.update(a.lower() for a in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", val))
            if key == "full name":
                names.add(val)
            elif key in ("total experience", "experience", "current company", "education"):
                names.update(re.findall(r"\b(?:at|@)\s+([A-Z][\w&.\-]*(?:\s+[A-Z][\w&.\-]*){0,3})", val))
                if key == "education":
                    names.update(p.strip() for p in val.split(",")[1:2])  # "B.Tech ..., College Name, 2022 - 2026"
        section = ""
        for line in read(db.ROOT / "resume" / "master.md").splitlines():
            if line.startswith("## "):
                section = line.lower()
            elif line.startswith("### ") and ("experience" in section or "education" in section):
                parts = [p.strip() for p in line[4:].split("|")]
                if len(parts) > 1:
                    names.add(parts[1].split(",")[0])
        key = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
        _OWN = ({key(n) for n in names if len(key(n)) >= 3 and re.search(r"[a-z]", key(n))}, mails)
    return _OWN


def is_own(company):
    k = re.sub(r"[^a-z0-9]", "", (company or "").lower())
    # "Acme Pune" is yours if you work at Acme; "Globex" is NOT yours just because
    # you were at "Globex Academy"
    return len(k) >= 3 and any(k.startswith(o) for o in own_info()[0])


GREETING = re.compile(r"^\s*(?:hi|hello|dear|greetings,?)\s+(?:to\s+)?(?:the\s+)?([A-Z][\w&.\-]*(?:\s+[A-Z][\w&.\-]*){0,3})"
                      r"\s+(?:hiring\s+|recruitment\s+|talent\s+|hr\s+)?team\b", re.I | re.M)


_KEY = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
NAME_WORD = re.compile(r"&|[A-Za-z0-9][A-Za-z0-9&.'’\-]*")
LABEL_TAIL = re.compile(r"(careers?|jobs?|hr|hiring|recruit(?:ment|ing)?|talent|mail|team|official)$")


def _calm(name):
    """'ACME SOLUTIONS INC' -> 'Acme Solutions Inc', 'GLOBEXA' -> 'Globexa'; acronyms like 'IBM', 'XYZ' stay."""
    if not name.isupper():
        return name
    return " ".join(w.title() if (len(w) >= 5 and w != "LLC") or w in ("INC", "LTD", "PVT", "CORP") else w for w in name.split())


def pretty_company(label, *texts):
    """'smithjones' (from careers@smithjones.com) -> 'Smith & Jones' when the email writes it like that.
    Looks for 1 to 5 words in the email whose letters are exactly the address label; otherwise 'Smithjones'."""
    targets = [_KEY(label)]
    short = LABEL_TAIL.sub("", targets[0])   # 'hackerrankcareers' -> 'hackerrank'
    if len(short) >= 3 and short != targets[0]:
        targets.append(short)
    for text in texts:
        words = NAME_WORD.findall(text or "")
        for i in range(len(words)):
            for n in range(1, 6):
                phrase = words[i:i + n]
                if len(phrase) < n:
                    break
                k = _KEY("".join(phrase))
                if k in targets and any(ch.isupper() for ch in "".join(phrase)):
                    return _calm(" ".join(phrase).strip(".'’-& "))
                if not any(t.startswith(k) for t in targets):
                    break
    return label.replace("-", " ").title()


def company_from(addr, subject="", body="", name=""):
    dom = addr.split("@")[-1].lower()
    if dom and dom not in cr.PUBLIC_DOMAINS and not ATS.search(dom):
        labels = dom.split(".")[:-1]
        while labels and labels[-1] in SLD:
            labels.pop()
        labels = [l for l in labels if l not in SKIP_LABELS]
        if labels:
            # the way the email itself writes the name: sender name, subject, then the text
            return pretty_company(labels[-1], name, subject, body[:4000])
    c, _ = portal_guess(subject, name)
    if c and not is_own(c):
        return c
    m = GREETING.search(body[:300])  # "Hi Nimbus Labs team," / "Dear Acme Hiring Team"
    c = re.sub(r"(?:\s+(?:hiring|recruitment|recruiting|talent|hr))+$", "", m.group(1), flags=re.I).strip(" .-") if m else ""
    if c and not is_own(c) and c.lower() not in ("hiring", "recruitment", "recruiting", "hr", "talent", "the"):
        return c
    for m in re.finditer(r"\b(?:at|@|with)\s+([A-Z][A-Za-z0-9&.\-]+(?:\s+[A-Z][A-Za-z0-9&.\-]+){0,3})", subject + "\n" + body[:800]):
        if not is_own(m.group(1)):  # "I'm an intern at <your company>" is about you, not them
            return m.group(1).strip(" .-")
    m = re.search(r"\b(?:from|at)\s+([A-Z][A-Za-z0-9&]+)", name or "")
    return m.group(1) if m and not is_own(m.group(1)) else ""


BAD_POSITIONS = {"the", "a", "an", "this role", "this position", "job", "the job", "a job", "this", "it", "position", "role", "received", "submitted", "next steps"}


# words a job title almost always has; a guess without one is a sentence fragment, not a position
TITLE_WORD = re.compile(
    r"\b(engineer\w*|developer|dev|sde|swe|intern|internship|analyst|scientist|programmer|trainee|apprentice\w*|fresher|"
    r"graduate|manager|specialist|designer|consultant|associate|lead|architect|executive|coordinator|administrator|"
    r"admin|editor|writer|researcher|fellow\w*|officer|representative|technician|tester|devops|mlops|teacher|"
    r"operations|marketing|programme|program|full[- ]?stack|backend|frontend|data|ai|ml|python|java|sales|support)\b", re.I)
# the same minus words that also appear in project / course names ("AI Resume Ranking System")
STRONG_TITLE = re.compile(
    r"\b(engineer\w*|developer|sde|swe|intern|internship|analyst|scientist|programmer|trainee|apprentice\w*|fresher|"
    r"graduate|manager|specialist|designer|consultant|associate|architect|executive|coordinator|administrator|"
    r"editor|writer|researcher|fellow\w*|officer|representative|technician|tester|teacher|programme)\b|\broles?$", re.I)
# "<trigger> the <Position> role at <Company>" in thank-you, assessment and interview emails
BODY_TRIGGERS = re.compile(
    r"(?:interest in|applying (?:for|to)|applied (?:for|to)|application (?:for|to)|applications? for|"
    r"shortlisted for|assessment for|interviews? for|considered for|candidature for|selected for|"
    r"hiring for|drive for|invites? you to apply for|in queue for|moving forward with|complete the|opportunity (?:for|as)|opening for|vacancy for|"
    r"role of|position of|post of|position:|role:|job title:|position applied:)\s+"
    r"(?:the |our |an? |this |both )?(?:position |role |post |opening )?(?:of |as )?", re.I)
STOP_AT = re.compile(
    r"\s+(?:role|position|opening|post|vacancy|job|opportunity|requisition)\b|\s+(?:at|with|in|for|on|from|and we|"
    r"has|have|is|was|we|you|which|that|here|team|profiles?|interviews?|assessments?|tests?|where|who|so)\b|(?<!\bJr)(?<!\bSr)\.|[,;!?:(\n]|\s+[-–—|]\s+|\s{2,}|$", re.I)


def _plain(text):
    text = html.unescape(text or "").replace("\xa0", " ").replace("\u200b", "")
    text = re.sub(r"<[^>]+>|[*_]{1,3}", " ", text)   # html tags, *bold* / _italic_ markers
    return re.sub(r"[ \t]+", " ", text)


def _tidy_position(p):
    p = re.sub(r"\s+", " ", p).strip(" ,:;-–—|\"'*")
    p = re.sub(r"(?<!\bJr)(?<!\bSr)\.+$", "", p).strip()
    p = re.sub(r"^(?:the|our|an?|this)\s+", "", p, flags=re.I)
    p = re.sub(r"^\(?[A-Z]{0,3}\d{4,}\)?\s+", "", p)                          # leading job id: R123456 Acme ...
    p = re.sub(r"\s*\((?:job ?id|req\w*|ref\w*)\b[^)]*\)$", "", p, flags=re.I)              # (Job ID: 34893)
    p = re.sub(r"\s*[-–(]?\s*\(?(?:job id:?\s*)?[A-Z]{0,3}-?\d{4,}\)?$", "", p, flags=re.I)  # trailing job id
    p = re.sub(r"\s+(?:roles?|positions?|openings?|profiles?|talent network)$", "", p, flags=re.I)
    return p[:1].upper() + p[1:] if p else ""


def _ok_position(p, need_title_word):
    return (2 < len(p) <= 70 and len(p.split()) <= 10 and re.search(r"[A-Za-z]{2}", p)
            and p.lower() not in BAD_POSITIONS and not re.match(r"(next step|update|status|confirm)", p, re.I)
            and not re.search(r"[?!@]|https?:|\b(you|your|if|we|our|please|us|my|i)\b", p, re.I)
            and (not need_title_word or TITLE_WORD.search(p)))


def _portal_body_position(company, body):
    """LinkedIn / job-site bodies: 'Your application was sent to <C> <Position> <C> <City> View job'."""
    if not company:
        return ""
    c = re.escape(company) + r"[®™]?(?!\w)"   # (?!\w) instead of \b: names can end in ")" like "Acme (YC W21)"
    for pat in (rf"application was sent to {c}\s+(.+?)\s+{c}",
                rf"saved your application for you\.?\s+(.+?)\s+(?:[-–—]\s+)?{c}",
                rf"(?:complete|finish) your application (?:to|for) {c}.*?\s{{2,}}(.+?)\s+{c}"):
        m = re.search(pat, body, re.I | re.S)
        if m:
            p = _shorten(m.group(1))
            if p:
                return p
    return ""


def _shorten(text):
    """A title that's too long ('Generative AI Engineer - Freshers 2026/27 (Computer Science or AI Only)'):
    try the part before ' - ' or '(' too."""
    full = _tidy_position(text)
    for cand in (full, *[_tidy_position(re.split(sep, full)[0]) for sep in (r"\s+[-–—|]\s+", r"\s*\(")]):
        if _ok_position(cand, False):
            return cand
    return ""


def _up_to_title_word(text):
    """'Software Developer ACME PRIVATE LIMITED Mumbai' -> 'Software Developer' (ends at the last job word)."""
    m = None
    for m in STRONG_TITLE.finditer(text[:90]):
        if m.end() > 70:
            break
        end = m.end()
    if not m:
        return ""
    rest = text[end:]
    if rest.startswith(" (") and ")" in rest[:40]:
        end += rest.index(")") + 1
    cand = _tidy_position(text[:end])
    return cand if _ok_position(cand, True) else ""


def position_from(subject, body):
    subject, body = _plain(subject), _plain(body)
    company, p = portal_guess(subject)
    p = _tidy_position(p)
    if p and _ok_position(p, False):
        return p
    p = _portal_body_position(company, body[:3000])
    if p:
        return p
    m = re.search(r"^(?:re:\s*)?your (.{3,60}?) (?:application|interview|assessment) is\b", subject, re.I)   # micro1
    if m and _ok_position(_tidy_position(m.group(1)), True):
        return _tidy_position(m.group(1))
    m = re.search(r"applied on \w+ \d{1,2}, \d{4}\s+(.+)", body[:2000], re.I)   # 'You applied for 1 job' digests
    if m and _up_to_title_word(m.group(1)):
        return _up_to_title_word(m.group(1))
    p = _classic_patterns(subject)   # your own subjects: 'Application for AI Engineer – R&D (Fresher) – <Your Name>'
    if p:
        return p
    # 'Acme Group | Project Coordinator Apprentice', 'R1 Interview Invite || AIML Intern || <Your Name>'
    for raw in re.split(r"\s+(?:\|\|?|[-–—])\s+", re.sub(r"^(?:re|fwd?):\s*", "", subject, flags=re.I)):
        part = _tidy_position(raw)
        if STRONG_TITLE.search(raw.strip()) and _ok_position(part, True) and not re.search(
                r"\b(application|applying|thank|update|reminder|invite|invitation|interviews?|assessment|round|drive|"
                r"walk[- ]?in|schedule|result|congratulations|confirm|received|regarding|next|complete|verify|"
                r"opportunit\w*|urgent|vacancy|hiring|welcome|live|assignment|task)\b", part, re.I):
            return part
    for m in BODY_TRIGGERS.finditer(subject + "\n" + body[:3000]):
        rest = (subject + "\n" + body[:3000])[m.end():m.end() + 120]
        stop = STOP_AT.search(rest)
        end = stop.start() if stop else len(rest)
        if rest[end:end + 1] == "(" and ")" in rest[end:end + 30]:   # keep "(Trainee)", "(Remote)"
            end = rest.index(")", end) + 1
        cand = _tidy_position(rest[:end])
        if _ok_position(cand, True) and (not company or cand.lower() != company.lower()):
            return cand
    return _classic_patterns(body[:2000])


def _classic_patterns(text):
    for pat in POSITION_PATTERNS:
        m = re.search(pat, text, re.I)
        if m:
            pos = re.sub(r"\s+", " ", m.group(1)).strip(" .,:;-–|\"'")
            if 2 < len(pos) <= 60 and re.search(r"[A-Za-z]{2}", pos) and pos.lower() not in BAD_POSITIONS \
                    and not re.match(r"(next step|update|status|confirm)", pos, re.I) \
                    and not re.search(r"[?!]|\b(you|your|if|we|our|please)\b", pos, re.I):
                return pos[:1].upper() + pos[1:]
    return ""


def attachments_of(msg):
    return [p.get_filename() for p in msg.walk() if p.get_filename()]


# ---------- scoring ----------

def score_sent(subject, body, attach):
    s, why = 0, []
    if any(ATTACH_CV.search(a) for a in attach):
        s += 3; why.append("resume/CV attached")
    elif any(a.lower().endswith((".pdf", ".doc", ".docx")) for a in attach):
        s += 1; why.append("document attached")
    if SUBJ_APPLY.search(subject):
        s += 2; why.append("subject mentions application/resume")
    if BODY_APPLY.search(body):
        s += 2; why.append("text says applying / resume attached")
    if JOB_WORDS.search(subject + " " + body[:3000]):
        s += 1; why.append("job words")
    if NOT_JOB.search(subject + " " + body[:3000]):
        s -= 4; why.append("looks personal / customer care")
    return s, why


def is_bulk(h):
    """Mass mail: unsubscribe link, bulk precedence, or the Feedback-ID that bulk senders use for Gmail."""
    return bool(h.get("List-Unsubscribe") or h.get("Feedback-ID")) or \
        (h.get("Precedence") or "").lower() in ("bulk", "list")


def score_inbound(msg, sender, subject, body):
    text = subject + "\n" + body[:4000]
    bulk = is_bulk(msg)
    if cr.REJECT.search(text) and JOB_WORDS.search(text):
        cat = "rejection"
    elif cr.OFFER.search(subject) or (not bulk and OFFER_STRICT.search(body[:4000])):
        cat = "offer"
    elif ACK.search(text):
        cat = "application_received"
    elif cr.INTERVIEW.search(text) and JOB_WORDS.search(text):
        cat = "interview"
    elif OUTREACH.search(text):
        cat = "outreach"
    else:
        cat = None
    s = 3 if cat else 0
    if RECRUITER_TITLE.search(body[-1500:]) or RECRUITER_TITLE.search(msg.get("From", "")):
        s += 2
    if JOB_WORDS.search(text):
        s += 1
    if ATS.search(sender):
        s += 1
    automated = bool(AUTOMATED.search(sender)) or bool(cr.NOREPLY.search(sender))
    if bulk or automated:
        # machines may only tell you "we got your application" or "rejected";
        # interview invites / offers / outreach must come from a person or a real hiring system
        trusted_system = ATS_SYSTEMS.search(sender) and not AUTOMATED.search(sender)
        if cat in ("application_received", "rejection") and not AUTOMATED.search(sender.split("@")[0]):
            pass
        elif cat in ("interview", "offer") and trusted_system:
            pass
        else:
            return -10, None
    if NOT_JOB.search(text) or PROMO.search(text):
        s -= 4
    return s, cat


# ---------- IMAP helpers ----------

HEAD = "(X-GM-THRID BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM TO CC SUBJECT IN-REPLY-TO REFERENCES LIST-UNSUBSCRIBE PRECEDENCE FEEDBACK-ID)])"
FULL = "(X-GM-THRID BODY.PEEK[]<0.60000>)"   # sent: first 60 KB = headers, text and attachment names, not whole PDFs
FULL_IN = "(X-GM-THRID BODY.PEEK[]<0.20000>)"  # inbox: first 20 KB is plenty for the text


def _search(M, query):
    typ, data = M.search(None, "X-GM-RAW", '"' + query.replace('"', "") + '"')
    return data[0].split() if typ == "OK" and data and data[0] else []


def _fetch(M, nums, what, batch):
    """{num: (thread_id, bytes)}; one IMAP round trip per batch (round trips are the slow part)."""
    out = {}
    nums = sorted(set(nums), key=int)
    for i in range(0, len(nums), batch):
        typ, data = M.fetch(b",".join(nums[i:i + batch]), what)
        for d in data or []:
            if isinstance(d, tuple):
                head = d[0]
                m = re.search(rb"X-GM-THRID (\d+)", head)
                out[head.split()[0]] = (m.group(1).decode() if m else None, d[1])
    return out


def _known_ids(con):
    ids = set()
    for sql in ("SELECT message_id FROM messages", "SELECT message_id FROM seen", "SELECT message_id FROM scan_skip",
                "SELECT message_id FROM review", "SELECT message_id FROM inbound"):
        ids |= {r[0] for r in con.execute(sql)}
    return ids


def _when(msg):
    try:
        return parsedate_to_datetime(msg.get("Date")).astimezone().replace(tzinfo=None)
    except Exception:
        return dt.datetime.now()


def _inbox_worth_reading(h, sender):
    """Header-only filter: job alerts, newsletters and other bulk mail never get downloaded."""
    subject = cr.header(h, "Subject")
    bulk = is_bulk(h)
    local = sender.split("@")[0]
    if AUTOMATED.search(local) or AUTOMATED.search(sender.split("@")[-1].split(".")[0]):
        return bool(ACK.search(subject) or cr.REJECT.search(subject))
    if bulk or cr.NOREPLY.search(sender):
        return bool(ATS.search(sender) or ACK.search(subject) or cr.REJECT.search(subject)
                    or cr.INTERVIEW.search(subject))
    return True


# ---------- main entry ----------

def run(M, con, me, dry=False, start=None, end=None, rescan_sent=False):
    """Returns a dict for the daily report. M must have a mailbox selected (All Mail).
    start/end (dates): import that range (history); otherwise scan since the last run."""
    res = {"added": [], "review": [], "inbound": [], "auto_tracked": [], "note": ""}
    if "X-GM-EXT-1" not in M.capabilities:
        res["note"] = "Phone/web and recruiter email scan needs Gmail; skipped."
        return res
    last = db.kv_get(con, "last_scan")
    if start is None:
        start = (dt.date.fromisoformat(last) - dt.timedelta(days=2)) if last else \
            dt.date.today() - dt.timedelta(days=FIRST_LOOKBACK_DAYS)
    rng = f"after:{(start - dt.timedelta(days=1)).strftime('%Y/%m/%d')}"
    if end:
        rng += f" before:{(end + dt.timedelta(days=1)).strftime('%Y/%m/%d')}"
    known = _known_ids(con)
    ignored = {r[0] for r in con.execute("SELECT addr FROM ignored_senders")}
    tracked = {r[0].lower() for r in con.execute("SELECT email FROM applications")}
    tracked_msgids = {r[0] for r in con.execute("SELECT message_id FROM messages")}

    def mark_seen(mid, table="seen"):
        if not dry and mid:
            con.execute(f"INSERT OR IGNORE INTO {table} VALUES (?,?)", (mid, db.now()))

    # rescan_sent: look again at sent mail that was skipped before (after a scoring fix)
    known_sent = known - {r[0] for r in con.execute("SELECT message_id FROM seen")} if rescan_sent else known

    def heads(query, skip):
        """Search, then read only the small headers of messages we haven't handled yet."""
        out = []
        for num, (thr, raw) in _fetch(M, _search(M, query), HEAD, 400).items():
            h = email.message_from_bytes(raw)
            mid = (h.get("Message-ID") or "").strip()
            if mid and mid not in skip:
                out.append((num, thr, h, mid))
        return out

    # 1) sent from phone / web
    q = (f"in:sent {rng} {{resume cv curriculum application applying apply candidature position role "
         f"opening vacancy job internship}}")
    keep = []
    for num, thr, h, mid in heads(q, known_sent):
        to = [a for _, a, _ in cr.addrs(h, "To", "Cc")]
        to = [a for a in to if a != me and a not in own_info()[1]]  # not to yourself (any of your addresses)
        if not to or (h.get("In-Reply-To") and h.get("In-Reply-To").strip() in tracked_msgids):
            mark_seen(mid)  # note to self, or a reply inside a tracked thread
            continue
        keep.append(num)
    for num, (thr, raw) in _fetch(M, keep, FULL, 60).items():
        msg = email.message_from_bytes(raw)
        mid = (msg.get("Message-ID") or "").strip()
        parsed = [x for x in cr.addrs(msg, "To", "Cc") if x[1] != me]
        to = [a for _, a, _ in parsed]
        fancy = bool(parsed) and parsed[0][2]
        subject = cr.header(msg, "Subject")
        draft = db.match_draft(con, to[0], subject)
        if draft:  # a Jobx draft you sent from Gmail, or one Gmail sent on schedule: track it with its real details
            sent_at = _when(msg).isoformat(timespec="seconds")
            res["added"].append(dict(company=draft["company"], position=draft["position"], to_addr=to[0], subject=subject))
            if not dry:
                payload = json.loads(draft["payload"])
                con.commit()  # record_sent writes on its own connection
                app_id = db.record_sent(payload, mid, ts=sent_at)
                if draft["table"] == "drafts":
                    con.execute("UPDATE drafts SET status='sent', app_id=? WHERE id=?", (app_id, draft["id"]))
                else:
                    con.execute("UPDATE scheduled SET status='sent', sent_at=?, result=? WHERE id=?",
                                (sent_at, f"Sent by Gmail. Tracker id: {app_id}.", draft["id"]))
                con.commit()
            continue
        body = cr.strip_quoted(cr.body_text(msg))
        attach = attachments_of(msg)
        score, why = score_sent(subject, body, attach)
        if fancy:
            why.append(FANCY_NOTE.format(to[0]))
        item = dict(message_id=mid, thread_id=thr, sent_at=_when(msg).isoformat(timespec="seconds"), to_addr=to[0],
                    subject=subject, snippet=" ".join(body.split())[:240], body=body[:20000],
                    attachments=json.dumps(attach), company=company_from(to[0], subject, body),
                    position=position_from(subject, body), score=score, reasons=", ".join(why))
        if score >= AUTO_ADD_SCORE:
            res["added"].append(item)
            if not dry:
                db.add_application_row(
                    con, company=item["company"] or "Unknown company", position=item["position"] or "Unknown position",
                    email=item["to_addr"], subject=subject, body=item["body"], sent_at=item["sent_at"], status="sent",
                    source="phone/web", message_id=mid, thread_id=thr, attachments=attach,
                    note="found in Gmail Sent: " + item["reasons"])
                if fancy:
                    con.execute("UPDATE applications SET error=? WHERE email=? AND error IS NULL",
                                (FANCY_NOTE.format(to[0]), to[0]))
                tracked.add(item["to_addr"])
        elif score >= REVIEW_SCORE:
            res["review"].append(item)
            if not dry:
                cols = ",".join(item)
                con.execute(f"INSERT OR IGNORE INTO review({cols}) VALUES ({','.join('?' * len(item))})", tuple(item.values()))
        else:
            mark_seen(mid)

    # 2) recruiter / portal emails in the inbox that are not replies to a tracked application
    q = (f"in:inbox {rng} -from:me -category:promotions -category:social -category:forums {{\"your profile\" opportunity "
         f"opening hiring interview \"your application\" applying recruiter \"talent acquisition\" resume cv shortlisted "
         f"position role}}")
    keep = []
    for num, thr, h, mid in heads(q, known):
        sender = (cr.addrs(h, "From") or [("", "", False)])[0][1]
        refs = (h.get("In-Reply-To", "") + " " + h.get("References", "")).split()
        if sender == me or sender in tracked or any(r in tracked_msgids for r in refs):
            continue  # yours, or handled by the reply check
        if sender in ignored or not _inbox_worth_reading(h, sender):
            mark_seen(mid, "scan_skip")  # alerts / newsletters: never downloaded or looked at again
            continue
        keep.append(num)
    for num, (thr, raw) in _fetch(M, keep, FULL_IN, 100).items():
        msg = email.message_from_bytes(raw)
        mid = (msg.get("Message-ID") or "").strip()
        name, sender, _ = (cr.addrs(msg, "From") or [("", "", False)])[0]
        subject = cr.header(msg, "Subject")
        body = cr.strip_quoted(cr.body_text(msg))
        score, cat = score_inbound(msg, sender, subject, body)
        if not cat or score < INBOUND_SCORE:
            mark_seen(mid, "scan_skip")  # never looked at again
            continue
        item = dict(message_id=mid, thread_id=thr, received_at=_when(msg).isoformat(timespec="seconds"),
                    from_addr=sender, from_name=cr.hdr(name), company=company_from(sender, subject, body, cr.hdr(name)),
                    position=position_from(subject, body), subject=subject,
                    snippet=" ".join(_plain(body).split())[:280], category=cat, score=score)
        if not item["position"]:   # reminders often don't name the job: use the one you already track there
            app = db.find_app_for_company(con, item["company"])
            if app and app["position"] != "Unknown position":
                item["position"] = app["position"]
        res["inbound"].append(item)
        if not dry:
            cols = ",".join(item)
            con.execute(f"INSERT OR IGNORE INTO inbound({cols}) VALUES ({','.join('?' * len(item))})", tuple(item.values()))

    if not dry:
        if not end:
            db.kv_set(con, "last_scan", dt.date.today().isoformat())
        con.commit()
        res["auto_tracked"] = db.auto_track_confirmations(con)  # "your application was sent to ..." -> tracked
        con.commit()
        res["linked"] = db.sync_inbound_progress(con)  # interview / offer / rejection emails -> rounds of tracked jobs
        old = db.kv_get(con, "scanned_from")
        if not old or start.isoformat() < old:
            db.kv_set(con, "scanned_from", start.isoformat())
        con.commit()
    return res
