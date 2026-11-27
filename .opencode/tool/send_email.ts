import { tool } from "@opencode-ai/plugin"
import { checkEmail, emailArgs, kindOf } from "../lib/email"
import { rootOf, runPy } from "../lib/py"

export default tool({
  description:
    "Send a job application email, a follow-up, or a retry of a failed send NOW (Gmail SMTP, free). " +
    "ONLY call after the user has seen the full preview and chosen 'Send now'. Pass subject/body exactly as approved. " +
    "New application: to, subject, body, company, position (+ folder, style, options, attachments, application_dir, jd_url). " +
    "Follow-up: followup_of=<tracker id>, subject, body (threaded under the original automatically). " +
    "Retry a failed one: retry_of=<tracker id> plus the full fields. The user gets a final permission prompt. " +
    "If sending fails, the tracker stores it as 'failed' with the error.",
  args: emailArgs,
  async execute(args, ctx) {
    const root = rootOf(ctx)
    const attachments = checkEmail(args, root)
    const kind = kindOf(args)
    await ctx.ask({
      permission: "send_email",
      patterns: [args.to ?? `followup:${args.followup_of}`],
      always: [],
      metadata: { kind, to: args.to, cc: args.cc, subject: args.subject, attachments },
    })
    const out = await runPy(root, "send_mail.py", [], JSON.stringify({ ...args, attachments }))
    return { title: `Sent ${kind}${args.to ? " to " + args.to : ""}`, output: out }
  },
})
