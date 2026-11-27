---
name: job-email
description: Rules, structure and a self-check for writing job application and follow-up emails that sound human and get replies. Load before writing or rewriting any job email.
license: MIT
---

# Writing job application emails

## Before you write, read these (in this order)
1. `learning/lessons.md`: rules learned from the user's past edits. Higher `xN` = stronger. These override the defaults below.
2. `examples/*.txt` and `examples/auto/*.txt`: emails the user likes, or ones that got interviews. Copy their tone and structure, never their facts.
3. `profile.md` (including its "Extra project details from GitHub" section, which is allowed in emails), the chosen resume, the folder's `notes.md`, and `github_project` output for the projects the user picked: the ONLY allowed source of facts.
   Mention the projects the user picked (Step 2b), most relevant first; don't bring in others. Never link a private repo.

## What a recruiter needs in 10 seconds
1. Which role you are applying for (and the job ID if there is one).
2. Why you fit: the JD's top 1 to 3 requirements, each matched to concrete proof (a project, a number, a tool, a result).
3. What to do next: the resume is attached, and you are available to talk.

## Structure
**Subject**: use the JD's required format if it gives one. Otherwise `Application: <Role> - <Full Name>` (+ `| <Job ID>` if ticked). Under 70 characters.

**Greeting**: `Hi <First name>,` if the recruiter is named, else `Hi <Company> team,` or `Hello Hiring Team,`. Never "Dear Sir/Madam", never "To whom it may concern".

**Opening (1 to 2 sentences)**: who you are + the role + where you saw it. Get to the point in the first sentence.
- Good: "I'm applying for the Data Analyst role at Acme that I saw on LinkedIn. I have 2 years of experience building SQL and Power BI reporting for sales teams."
- Bad: "I hope this email finds you well. I am writing to express my keen interest in..."

**Proof (the body)**: map JD requirement to evidence. One requirement per sentence or short paragraph. Use the JD's own words for skills (ATS and humans both scan for them), but only for skills the user really has.
- Good: "Your posting asks for dashboarding in Power BI. At XYZ I built 6 dashboards that the sales team now uses every week, and cut monthly reporting from 2 days to 3 hours."
- Bad: "I am a highly motivated, detail-oriented team player with a passion for data."

**Close (1 to 2 sentences)**: resume attached + a simple ask. "My resume is attached. I'd be glad to talk this week if the role is still open."

**Signature**: from `profile.md`, plus only the links and phone the user ticked.

## When the JD asks for something
- Answer every ask from the JD (examples, questions, a link, CTC, a subject format). Recruiters filter on this first: missing it often means rejection.
- Put each answer in its own short block with a plain label, after the intro: `Prompt examples:` then 2 or 3 numbered items, one or two lines each (what it did, technique, real result). Longer material goes in the attached PDF; say so in one line ("I've attached 3 prompts with the full text.").
- Use the exact subject format the JD gives, even if it breaks the usual subject rule.
- Answers count apart from the style length: keep the rest of the email at its normal length.
- Never invent prompts, results or numbers. A drafted example must be approved by the user before sending.

## Length by style
| Style | Words (body) | Proof points |
|---|---|---|
| Short | 80 to 120 | 1 to 2 |
| Descriptive | 180 to 250 | 3, in 2 to 3 short paragraphs |
| Customized | what the user asked | as asked |

## Banned (rewrite if any appear)
- Openers/fillers: "I hope this email finds you well", "I am writing to express", "I am reaching out", "Please find attached" (say "My resume is attached"), "I would like to take this opportunity".
- Hype words: passionate, thrilled, excited to apply, keen interest, dynamic, synergy, leverage, cutting-edge, world-class, esteemed organization, results-driven, go-getter, team player, hardworking, detail-oriented, self-motivated, highly motivated.
- AI tells: em dashes (—), "not only X but also Y", lists of three adjectives, "In today's fast-paced world", "I believe I would be a great fit", ending with "Looking forward to hearing from you!" plus "Thank you for your time and consideration" together (pick one, short).
- Markdown in the body (no **bold**, no bullets with `*`). Plain text only. Simple hyphen bullets are OK only in Descriptive style, max 3.
- Money in a currency other than the one in `profile.md` (Expected CTC). Copy the amount exactly from `profile.md`; never convert or invent one. For Indian Rupees write it the Indian way: `₹8 LPA` (yearly) or `₹25,000/month` (stipend).
- Anything not found in profile/resume/notes. No invented numbers, tools, years or links.

If the `humanizer` skill is available, also apply its checklist in your final pass, but keep the email's facts and structure.

## Follow-up emails
- Sent as a reply in the same thread, so the subject is `Re: <original subject>` (the tool does this).
- 40 to 80 words. First follow-up: polite check-in + one new, relevant point (a recent project, a new certification, or a sharper match to the JD). Second (final) follow-up: very short, says it is the last note, leaves the door open.
- Never guilt-trip ("I haven't heard back"), never "just following up" / "just checking in" as the opening words.
- Good: "Hi Priya, a quick note on my Data Analyst application from 18 Nov. Since then I finished a churn-analysis project in SQL and Python (link). It's close to the retention work in your posting. Happy to share more or talk whenever suits you."

## Self-check (do this BEFORE showing the preview, fix anything that fails, then report it)
- Every JD ask is answered (or the user chose to skip it), and the subject follows the JD's format if it gives one.
Score the draft and show one line above the preview:
`Check: covers X/Y top JD requirements · N words (target A-B) · 0 banned phrases · all facts sourced · subject OK · JD asks answered A/B`

1. List the JD's top requirements (from Step 1). For each one the user really has, is it in the email with proof? Count X of Y.
2. Count body words. Inside the style's range?
3. Scan for every banned phrase and for em dashes. Must be 0.
4. Every claim (numbers, tools, years, project names, links) traceable to profile/resume/notes? If not, remove it.
5. Subject under 70 characters and follows the JD's required format if given.
6. Every lesson in `learning/lessons.md` respected?
7. Read it once as the recruiter: would you know in 10 seconds what role, why this person, and what next?
