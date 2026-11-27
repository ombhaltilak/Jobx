import { tool } from "@opencode-ai/plugin"
import { checkEmail, emailArgs, kindOf } from "../lib/email"
import { rootOf, runPy } from "../lib/py"

export default tool({
  description:
    "Schedule the approved email to be sent later. Use when the user picks 'Schedule for later'. Same fields as send_email " +
    "plus send_at in LOCAL time 'YYYY-MM-DDTHH:MM' (24h). " +
    "via='gmail' (default): the email goes into Gmail Drafts with the resume attached and Google sends it at that time " +
    "(within 5 minutes), even if the laptop is off. Needs the one-time free Apps Script setup; if the result says it is not " +
    "set up, tell the user (README 'Schedule with Gmail') and offer via='laptop' or save_draft instead. " +
    "via='laptop': this computer sends it (if it is off, as soon as it is back on). " +
    "Approving this is the user's approval to send at that time. Cancel or move with tracker_cancel_scheduled.",
  args: {
    ...emailArgs,
    send_at: tool.schema.string().describe("Local time, format YYYY-MM-DDTHH:MM, e.g. 2026-11-27T09:30"),
    via: tool.schema.enum(["gmail", "laptop"]).optional().describe("Who sends it. Default gmail."),
  },
  async execute(args, ctx) {
    const root = rootOf(ctx)
    if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(args.send_at)) throw new Error("send_at must look like 2026-11-27T09:30")
    const { send_at, via = "gmail", ...email } = args
    const attachments = checkEmail(email, root)
    await ctx.ask({
      permission: "schedule_email",
      patterns: [email.to ?? `followup:${email.followup_of}`],
      always: [],
      metadata: { kind: kindOf(email), send_at, via, to: email.to, subject: email.subject, attachments },
    })
    const payload = JSON.stringify({ ...email, attachments })
    const out =
      via === "gmail"
        ? await runPy(root, "send_mail.py", ["--schedule", send_at], payload)
        : await runPy(root, "jobx.py", ["schedule", "--at", send_at], payload)
    return { title: `Scheduled (${via}) for ${send_at.replace("T", " ")}`, output: out }
  },
})
