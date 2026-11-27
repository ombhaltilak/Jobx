import { tool } from "@opencode-ai/plugin"
import { rootOf, runPy } from "../lib/py"

const S = tool.schema
const STATUSES = ["sent", "followed_up", "replied", "interview", "offer", "rejected", "no_response", "bounced", "failed", "withdrawn", "not_relevant", "other"] as const

export const check = tool({
  description:
    "Duplicate check before writing a new application. Matches company + position + recipient email against everything sent. " +
    "Verdicts: duplicate (same company and same position), same_company_other_role (OK, different position), " +
    "same_recruiter_other_company, failed_before (an earlier send failed: offer retry), new.",
  args: { company: S.string(), position: S.string(), email: S.string().optional() },
  async execute(a, ctx) {
    return runPy(rootOf(ctx), "jobx.py", ["check", "--company", a.company, "--position", a.position, "--email", a.email ?? ""])
  },
})

export const list = tool({
  description: "List tracked applications with status, follow-up count, last reply and errors. Filters are optional; dates are YYYY-MM-DD.",
  args: {
    status: S.enum(STATUSES).optional(),
    since: S.string().optional(),
    until: S.string().optional(),
    q: S.string().optional().describe("Search in company, position, email"),
  },
  async execute(a, ctx) {
    const args = ["list"]
    for (const k of ["status", "since", "until", "q"] as const) if (a[k]) args.push(`--${k}`, String(a[k]))
    return runPy(rootOf(ctx), "jobx.py", args)
  },
})

export const show = tool({
  description: "Full details of one application (including the email body that was sent) and its event history.",
  args: { id: S.number() },
  async execute(a, ctx) {
    return runPy(rootOf(ctx), "jobx.py", ["show", "--id", String(a.id)])
  },
})

export const update = tool({
  description: "Change an application's status by hand (for news that came by phone/LinkedIn, or to withdraw). Asks the user first.",
  args: { id: S.number(), status: S.enum(STATUSES), note: S.string().optional() },
  async execute(a, ctx) {
    await ctx.ask({ permission: "tracker_update", patterns: [String(a.id)], always: [], metadata: a })
    const args = ["update", "--id", String(a.id), "--status", a.status]
    if (a.note) args.push("--note", a.note)
    return runPy(rootOf(ctx), "jobx.py", args)
  },
})

export const due = tool({
  description: "Applications that need a follow-up now (no reply for 6+ days, fewer than 2 follow-ups).",
  args: {},
  async execute(_a, ctx) {
    return runPy(rootOf(ctx), "jobx.py", ["due"])
  },
})

export const insights = tool({
  description:
    "What has worked so far: reply/interview rates by email style, length, included items and position, plus a recommended style " +
    "(UCB bandit over past results). Use before asking the user which style to pick.",
  args: {},
  async execute(_a, ctx) {
    return runPy(rootOf(ctx), "jobx.py", ["insights"])
  },
})

export const refresh = tool({
  description: "Check the Gmail inbox now for replies, interviews, rejections and bounces, and update all statuses (same as the daily check).",
  args: {},
  async execute(_a, ctx) {
    await ctx.ask({ permission: "tracker_refresh", patterns: ["inbox"], always: ["inbox"], metadata: {} })
    return runPy(rootOf(ctx), "check_replies.py", [], undefined, 300_000)
  },
})

export const scheduled = tool({
  description: "List scheduled emails (pending, or failed when their time came) and Gmail drafts saved by Jobx that are not sent yet.",
  args: {},
  async execute(_a, ctx) {
    const root = rootOf(ctx)
    const sched = await runPy(root, "jobx.py", ["scheduled"])
    const drafts = await runPy(root, "jobx.py", ["drafts"])
    return `SCHEDULED:\n${sched}\n\nGMAIL DRAFTS NOT SENT YET:\n${drafts}`
  },
})

export const cancel_scheduled = tool({
  description: "Cancel a scheduled email, or move it to a new time (send_at 'YYYY-MM-DDTHH:MM'). Asks the user first.",
  args: { id: S.number(), send_at: S.string().optional().describe("Give this to reschedule instead of cancelling") },
  async execute(a, ctx) {
    await ctx.ask({ permission: "tracker_update", patterns: [`scheduled:${a.id}`], always: [], metadata: a })
    return a.send_at
      ? runPy(rootOf(ctx), "jobx.py", ["reschedule", "--id", String(a.id), "--at", a.send_at])
      : runPy(rootOf(ctx), "jobx.py", ["cancel", "--id", String(a.id)])
  },
})

export const progress = tool({
  description: "Selection result (waiting / in process / selected / not selected / withdrawn / not relevant / other, with the reason) and interview rounds per company.",
  args: {},
  async execute(_a, ctx) {
    return runPy(rootOf(ctx), "jobx.py", ["progress"])
  },
})

export const outcome = tool({
  description: "Mark an application selected / not selected / in process / waiting / withdrawn / not_relevant (not the user's field; give reason) / " +
    "other (e.g. fraud; reason required, e.g. 'Fraud / scam: asked for a training fee'), or add an interview round " +
    "(name like 'Online assessment', 'Technical round 1', 'HR round'; date YYYY-MM-DD; result scheduled|waiting_result|cleared|not_cleared|skipped). Asks the user first.",
  args: {
    id: S.number(),
    outcome: S.enum(["waiting", "in_process", "selected", "not_selected", "withdrawn", "not_relevant", "other"]).optional(),
    reason: S.string().optional().describe("For not_relevant / other: why, e.g. 'Not my domain: Java only' or 'Fraud / scam'"),
    round_name: S.string().optional(), round_date: S.string().optional(),
    round_result: S.enum(["scheduled", "waiting_result", "cleared", "not_cleared", "skipped"]).optional(),
    note: S.string().optional(),
  },
  async execute(a, ctx) {
    await ctx.ask({ permission: "tracker_update", patterns: [`app:${a.id}`], always: [], metadata: a })
    const root = rootOf(ctx)
    const out: string[] = []
    if (a.round_name) {
      const args = ["round", "--id", String(a.id), "--name", a.round_name, "--result", a.round_result ?? "scheduled"]
      if (a.round_date) args.push("--date", a.round_date)
      if (a.note) args.push("--notes", a.note)
      out.push(await runPy(root, "jobx.py", args))
    }
    if (a.outcome) {
      const args = ["outcome", "--id", String(a.id), "--outcome", a.outcome]
      if (a.note) args.push("--note", a.note)
      if (a.reason) args.push("--reason", a.reason)
      out.push(await runPy(root, "jobx.py", args))
    }
    return out.join("\n") || "Nothing to change: give outcome and/or round_name."
  },
})
