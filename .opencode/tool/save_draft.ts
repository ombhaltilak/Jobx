import { tool } from "@opencode-ai/plugin"
import { checkEmail, emailArgs, kindOf } from "../lib/email"
import { rootOf, runPy } from "../lib/py"

export default tool({
  description:
    "Save the approved email as a Gmail DRAFT with its attachments (e.g. the resume PDF): recipient, subject and body are all set, " +
    "so the user can open Gmail > Drafts on phone or web and send it. Nothing is sent. Use when the user picks 'Save as Gmail draft'. " +
    "Same fields as send_email. When the user later sends it from Gmail, the daily check tracks it with this company/position.",
  args: emailArgs,
  async execute(args, ctx) {
    const root = rootOf(ctx)
    const attachments = checkEmail(args, root)
    await ctx.ask({
      permission: "save_draft",
      patterns: [args.to ?? `followup:${args.followup_of}`],
      always: ["*"],
      metadata: { kind: kindOf(args), to: args.to, subject: args.subject, attachments },
    })
    const out = await runPy(root, "send_mail.py", ["--draft"], JSON.stringify({ ...args, attachments }))
    return { title: `Saved Gmail draft${args.to ? " to " + args.to : ""}`, output: out }
  },
})
